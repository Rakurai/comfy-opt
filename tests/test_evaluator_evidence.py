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
from pydantic import ValidationError

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import Failure, ResultsManifest
from comfy_opt.evaluator import StubCritic, evaluate_run
from tests.support.analyst_endpoint import configure_analyst
from tests.support.checks import fresh_target, write_goal
from tests.support.evidence import DECODED, MISSING, UNDECODED, build_replicas, build_run
from tests.support.goals import axis
from tests.support.optimize import LOCAL_MODEL
from tests.support.run_source import FakeRunSource
from tests.support.scoring import ScriptedScorer
from tests.support.standalone import evaluated, use

pytestmark = pytest.mark.usefixtures("isolated_git")

METRIC_NAMES = {"sharpness", "luminance_mean", "luminance_std", "clipped_dark", "clipped_bright"}
KINDS = (
    "replica_failed",
    "analyst_not_configured",
    "analyst_unavailable",
    "analyst_malformed",
    "not_judged",
)
NO_MISSING_EVIDENCE = dict.fromkeys(KINDS, 0)
STUB_IDENTITY = {
    "version": "pipeline-1",
    "kind": "stub",
    "components": {
        "analyst": "stub",
        "analyst_model": None,
        "analyst_prompt_version": None,
        "metrics": "metrics-1",
    },
}
SHIPPED_IDENTITY = {
    "version": "pipeline-1",
    "kind": "pipeline",
    "components": {
        "analyst": "chat-vision",
        "analyst_model": LOCAL_MODEL,
        "analyst_prompt_version": "analyst-1",
        "metrics": "metrics-1",
    },
}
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


def test_each_decoded_output_carries_its_five_metrics_and_the_aggregate_their_medians(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_replicas(tmp_path / "root", [[("9", DECODED)]] * 3)
    for replica, value in enumerate((0, 51, 255)):
        paint(run, replica, value)

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    for output, value in zip(outputs_of(document), (0, 51, 255), strict=True):
        assert output["metrics"] == pytest.approx(flat_metrics(value), abs=1e-9)
    # The median luminance is 0.2; a mean of the three would read 0.4.
    assert document["metrics"] == pytest.approx(
        {
            "sharpness": 0.0,
            "luminance_mean": 0.2,
            "luminance_std": 0.0,
            "clipped_dark": 0.0,
            "clipped_bright": 0.0,
        },
        abs=1e-9,
    )


def test_a_dedupe_group_counts_once_per_member_in_the_metric_medians(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_replicas(
        tmp_path / "root",
        [[("9", DECODED, "dark")], [("9", DECODED, "dark")], [("9", DECODED, "light")]],
    )
    for replica, value in enumerate((0, 0, 255)):
        paint(run, replica, value)

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    assert [o["metrics"]["luminance_mean"] for o in outputs_of(document)] == [0.0, 0.0, 1.0]
    # Counted once per member the median is 0.0; counted once per group it would be 0.5.
    assert document["metrics"]["luminance_mean"] == pytest.approx(0.0, abs=1e-9)
    assert document["metrics"]["clipped_dark"] == pytest.approx(1.0, abs=1e-9)


def test_outputs_without_a_readable_decoded_image_carry_no_metrics(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(
        tmp_path / "root", (("9", DECODED), ("20", MISSING), ("21", UNDECODED), ("22", DECODED))
    )
    paint(run, 0, 51)
    (run.path / "outputs/replica-0/22-0/out.png").unlink()

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    by_node = {o["identity"]["node_id"]: o for o in outputs_of(document)}
    assert by_node["22"]["status"] == "evaluator_failed_without_image"
    assert by_node["9"]["metrics"] == pytest.approx(flat_metrics(51), abs=1e-9)
    for node_id in ("20", "21", "22"):
        assert by_node[node_id]["metrics"] is None, node_id
    assert document["metrics"] == pytest.approx(flat_metrics(51), abs=1e-9)


def test_a_run_with_no_measurable_output_has_no_metric_medians(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root", (("9", MISSING), ("20", UNDECODED)))

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    assert document["metrics"] is None


def test_a_decoded_output_of_a_failed_run_is_measured_though_it_is_not_scored(
    target: Path, tmp_path: Path
) -> None:
    failure = Failure(phase="submit", code="comfy_rejected", message="rejected")
    evidence, run = build_run(tmp_path / "root", (("9", DECODED),), failure=failure)
    paint(run, 0, 255)

    result = evaluate_run(target, evidence, StubCritic())

    document = dumped(result.manifest)
    [output] = outputs_of(document)
    assert output["status"] == "evaluator_failed_with_image"
    assert output["metrics"] == pytest.approx(flat_metrics(255), abs=1e-9)
    assert document["metrics"] == pytest.approx(flat_metrics(255), abs=1e-9)
    assert (document["state"], result.aggregate_metrics, document["aggregates"]) == (
        "failed",
        {},
        {},
    )


def test_metrics_change_no_score_aggregate_or_state(target: Path, tmp_path: Path) -> None:
    evidence, run = build_run(tmp_path / "root", (("9", DECODED), ("20", DECODED)))
    paint(run, 0, 0)
    paint(run, 0, 255, node_id="20")
    scorer = ScriptedScorer(
        {"adherence": 0.8, "realism": 0.4, "composition": 0.2},
        {"adherence": 0.2, "realism": 0.4, "composition": 0.6},
    )

    result = evaluate_run(target, evidence, scorer)

    expected = {
        "adherence": 0.5,
        "realism": 0.4,
        "composition": 0.4,
        "weighted_blend": 0.46,
        "weighted_blend_std": 0.14,
    }
    assert result.aggregate_metrics == pytest.approx(expected)
    assert result.manifest.aggregates == pytest.approx(expected)
    assert set(result.aggregate_metrics).isdisjoint(METRIC_NAMES)
    assert result.manifest.state == "complete"
    assert [o.status for o in result.manifest.replicas[0].outputs] == ["scored", "scored"]
    assert "instability" in result.details


# E16: evaluator identity


def test_the_manifest_and_the_result_name_the_evaluator_by_version_kind_and_components(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root")

    result = evaluate_run(target, evidence, StubCritic())

    assert dumped(result.manifest)["evaluator"] == STUB_IDENTITY
    assert result.details["evaluator"] == STUB_IDENTITY


def test_an_evaluator_record_for_a_real_analyst_is_accepted_with_kind_pipeline(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root")
    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)
    document["evaluator"] = {
        "version": "pipeline-1",
        "kind": "pipeline",
        "components": {
            "analyst": "openai_chat",
            "analyst_model": "a-local-vision-model",
            "analyst_prompt_version": "analyst-1",
            "metrics": "metrics-1",
        },
    }

    manifest = ResultsManifest.model_validate(document)

    assert dumped(manifest)["evaluator"] == document["evaluator"]


# E17: missing evidence


def test_outputs_of_failed_replicas_record_replica_failed_and_the_aggregate_counts_them(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root",
        [[("9", DECODED)], [("9", MISSING)], [("9", UNDECODED)], [("9", DECODED)]],
    )

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    entries = [o["missing_evidence"] for o in outputs_of(document)]
    assert entries == [[], REPLICA_FAILED, REPLICA_FAILED, []]
    assert document["missing_evidence"] == {**NO_MISSING_EVIDENCE, "replica_failed": 2}


def test_a_run_missing_nothing_reports_every_kind_at_zero(target: Path, tmp_path: Path) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    assert [o["missing_evidence"] for o in outputs_of(document)] == [[], []]
    assert document["missing_evidence"] == NO_MISSING_EVIDENCE


def test_unscored_decoded_outputs_of_a_failed_run_record_only_their_own_empty_slots(
    target: Path, tmp_path: Path
) -> None:
    failure = Failure(phase="submit", code="comfy_rejected", message="rejected")
    evidence, _ = build_run(tmp_path / "root", (("9", DECODED), ("20", MISSING)), failure=failure)

    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)

    entries = {o["identity"]["node_id"]: o["missing_evidence"] for o in outputs_of(document)}
    assert entries == {"9": [], "20": REPLICA_FAILED}
    assert document["missing_evidence"] == {**NO_MISSING_EVIDENCE, "replica_failed": 1}


@pytest.mark.parametrize("kind", KINDS)
def test_every_missing_evidence_kind_is_accepted_with_or_without_a_target(
    target: Path, tmp_path: Path, kind: str
) -> None:
    evidence, _ = build_run(tmp_path / "root")
    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)
    output = document["replicas"][0]["outputs"][0]
    output["missing_evidence"] = [
        {"kind": kind, "target": "adherence"},
        {"kind": kind, "target": None},
    ]

    manifest = ResultsManifest.model_validate(document)

    assert dumped(manifest)["replicas"][0]["outputs"][0]["missing_evidence"] == [
        {"kind": kind, "target": "adherence"},
        {"kind": kind, "target": None},
    ]


@pytest.mark.parametrize("kind", ["analyst_key_missing", "evaluator_failed", ""])
def test_a_kind_outside_the_vocabulary_is_rejected(
    target: Path, tmp_path: Path, kind: str
) -> None:
    evidence, _ = build_run(tmp_path / "root")
    document = dumped(evaluate_run(target, evidence, StubCritic()).manifest)
    document["replicas"][0]["outputs"][0]["missing_evidence"] = [{"kind": kind, "target": None}]

    with pytest.raises(ValidationError):
        ResultsManifest.model_validate(document)


# Through `clo evaluate`: what a consumer reads


@pytest.fixture
def standalone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    return fresh_target(tmp_path)


def test_a_run_with_one_replica_failed_reports_metrics_identity_and_missing_evidence(
    standalone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = ExecutionError("3", "KSampler", "THE-RUNTIME-TEXT", "OutOfMemoryError", True)
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    names = [{"9": (f"{name}.png",)} for name in ("a", "b", "c", "d")]
    files = {"a.png": grey(0), "b.png": grey(10), "c.png": grey(51), "d.png": grey(255)}
    source = FakeRunSource(outcomes=outcomes, outputs_by_run=names, file_bytes=files)
    use(monkeypatch, source)
    configure_analyst(standalone, monkeypatch)

    evaluation, manifest = evaluated(standalone)

    [first, second, third, fourth] = outputs_of(manifest)
    assert second["status"] == "missing"
    assert (second["metrics"], second["missing_evidence"]) == (None, REPLICA_FAILED)
    for output, value in ((first, 0), (third, 51), (fourth, 255)):
        assert output["status"] == "scored"
        assert output["metrics"] == pytest.approx(flat_metrics(value), abs=1e-9)
        assert output["missing_evidence"] == []
    assert manifest["metrics"]["luminance_mean"] == pytest.approx(0.2, abs=1e-9)
    assert manifest["missing_evidence"] == {**NO_MISSING_EVIDENCE, "replica_failed": 1}
    assert manifest["evaluator"] == SHIPPED_IDENTITY
    assert evaluation["evaluator_version"] == "pipeline-1"
    assert evaluation["details"]["evaluator"] == SHIPPED_IDENTITY
    assert set(evaluation["aggregate_metrics"]) == {
        "placeholder_axis",
        "weighted_blend",
        "weighted_blend_std",
    }
