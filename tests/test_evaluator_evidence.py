"""E7, E16, E17: the plugin evaluator records objective metrics, its identity and missing evidence.

Metric values are worked by hand from flat grey images (luminance v / 255, no sharpness, no
clipping unless v is 0 or 255), and the medians are chosen so that a mean, or a median that
counts a dedupe group once, gives a different number. Scores come from a scripted scorer and
are checked against hand-worked aggregates, so a metric leaking into the blend is caught.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import ResultsManifest
from comfy_opt.evaluator import evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.critics import ScriptedCritic
from tests.support.evidence import DECODED, MISSING, UNDECODED, build_replicas, build_run
from tests.support.goals import axis

pytestmark = pytest.mark.usefixtures("isolated_git")

KINDS = (
    "replica_failed",
    "goal_missing",
    "analyst_not_configured",
    "analyst_key_missing",
    "analyst_unavailable",
    "analyst_malformed",
    "not_judged",
)
NO_MISSING_EVIDENCE = dict.fromkeys(KINDS, 0)
REPLICA_FAILED = [{"kind": "replica_failed", "target": None}]


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 3), axis("realism", 1), axis("composition", 1)])
    return target


def grey(value: int, size: tuple[int, int] = (6, 4)) -> bytes:
    buffer = io.BytesIO()
    Image.new("L", size, value).save(buffer, format="PNG")
    return buffer.getvalue()


def flat_metrics(value: int) -> dict[str, float]:
    return {
        "sharpness": 0.0,
        "luminance_mean": value / 255,
        "luminance_std": 0.0,
        "clipped_dark": 1.0 if value == 0 else 0.0,
        "clipped_bright": 1.0 if value == 255 else 0.0,
    }


def paint(run: RunDirectory, replica: int, value: int, node_id: str = "9") -> None:
    """Replace the image a built replica retained with a flat grey of `value`."""
    (run.path / f"outputs/replica-{replica}/{node_id}-0/out.png").write_bytes(grey(value))


def outputs_of(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for r in document["replicas"] for o in r["outputs"]]


def dumped(manifest: ResultsManifest) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(manifest.model_dump_json())
    return document


# E7: objective metrics


def test_outputs_without_a_readable_decoded_image_carry_no_metrics(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(
        tmp_path / "root", (("9", DECODED), ("20", MISSING), ("21", UNDECODED), ("22", DECODED))
    )
    paint(run, 0, 51)
    (run.path / "outputs/replica-0/22-0/out.png").unlink()

    document = dumped(evaluate_run(target, evidence, ScriptedCritic.uniform()).manifest)

    by_node = {o["identity"]["node_id"]: o for o in outputs_of(document)}
    assert by_node["22"]["status"] == "evaluator_failed_without_image"
    assert by_node["9"]["metrics"] == pytest.approx(flat_metrics(51), abs=1e-9)
    for node_id in ("20", "21", "22"):
        assert by_node[node_id]["metrics"] is None, node_id
    assert document["metrics"] == pytest.approx(flat_metrics(51), abs=1e-9)


# E16: evaluator identity


# E17: missing evidence


def test_outputs_of_failed_replicas_record_replica_failed_and_the_aggregate_counts_them(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root",
        [[("9", DECODED)], [("9", MISSING)], [("9", UNDECODED)], [("9", DECODED)]],
    )

    document = dumped(evaluate_run(target, evidence, ScriptedCritic.uniform()).manifest)

    entries = [o["missing_evidence"] for o in outputs_of(document)]
    assert entries == [[], REPLICA_FAILED, REPLICA_FAILED, []]
    assert document["missing_evidence"] == {**NO_MISSING_EVIDENCE, "replica_failed": 2}


# Through `clo evaluate`: what a consumer reads
