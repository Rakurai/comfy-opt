"""The manifest and status layout a consumer such as Trellis reads.

`tests/fixtures/consumer_example` holds manifests written by the real serializer: a scored run
with a partially failed replica, and a run with an unjudged image (no analyst). A change to what
the serializer writes shows up as a diff of the examples, and the numeric part of a full manifest
holds no free text. Regenerate the examples with `UPDATE_CONSUMER_EXAMPLE=1 uv run pytest
tests/test_manifest_compatibility.py` after a deliberate, additive layout change.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.run_record import ResultsManifest
from tests.support.analyst_endpoint import ANALYST_TEXTS, configure_analyst
from tests.support.checks import add_node, fresh_target, write_goal
from tests.support.goals import axis
from tests.support.pending import SETTLED_PARTIAL
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluated, set_platform_config, use

EXAMPLES = Path(__file__).parent / "fixtures" / "consumer_example"
RUNTIME_TEXT = "THE-RUNTIME-TEXT-9c1e"
DECODE_TEXT = "image file is truncated"


@pytest.fixture
def full_run(
    tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch
) -> tuple[dict[str, Any], dict[str, Any]]:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 1), axis("realism", 1)])
    for node_id in ("20", "21"):
        add_node(target, node_id, "SaveImage", {"filename_prefix": "x"})
    error = ExecutionError("3", "KSampler", RUNTIME_TEXT, "RuntimeError")
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    source = FakeRunSource(
        outcomes=outcomes,
        outputs={"9": ("good.png",), "20": ("truncated.png",), "21": ()},
        file_bytes={"truncated.png": png_bytes()[:24]},
    )
    use(monkeypatch, source)
    configure_analyst(target, monkeypatch)
    return evaluated(target)


@SETTLED_PARTIAL
def test_the_numeric_part_of_a_full_manifest_holds_no_free_text(
    full_run: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    evaluation, manifest = full_run

    assert len(manifest["replicas"]) == 4
    prose = manifest["prose"]
    assert RUNTIME_TEXT in json.dumps(prose)
    numeric = {key: value for key, value in manifest.items() if key != "prose"}
    assert RUNTIME_TEXT not in json.dumps(numeric)
    assert RUNTIME_TEXT not in json.dumps(evaluation)
    assert manifest["evaluator"]["kind"] == "pipeline"
    for text in ANALYST_TEXTS:
        assert text not in json.dumps(numeric)
        assert text not in json.dumps(evaluation)


@SETTLED_PARTIAL
def test_metrics_and_missing_evidence_are_numbers_in_the_numeric_part(
    full_run: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    _, manifest = full_run

    outputs = [o for r in manifest["replicas"] for o in r["outputs"]]
    measured = [o["metrics"] for o in outputs if o["status"] == "scored"]
    assert measured
    for metrics in [*measured, manifest["metrics"]]:
        assert set(metrics) == {
            "sharpness",
            "luminance_mean",
            "luminance_std",
            "clipped_dark",
            "clipped_bright",
        }
        assert all(type(value) is float for value in metrics.values())
    for output in outputs:
        for entry in output["missing_evidence"]:
            assert set(entry) == {"kind", "target"}
    counts = manifest["missing_evidence"]
    assert all(type(count) is int for count in counts.values())
    assert counts["replica_failed"] > 0
    assert set(manifest["evaluator"]) == {"version", "kind", "components"}


@SETTLED_PARTIAL
def test_output_checks_add_only_names_statuses_reasons_and_counts_to_the_numeric_part(
    tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 1)],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )
    error = ExecutionError("3", "KSampler", RUNTIME_TEXT, "RuntimeError")
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    use(monkeypatch, FakeRunSource(outcomes=outcomes))
    configure_analyst(target, monkeypatch)

    evaluation, manifest = evaluated(target)

    ResultsManifest.model_validate(manifest)
    outputs = [o for r in manifest["replicas"] for o in r["outputs"]]
    assert [len(o["checks"]) for o in outputs] == [2, 2, 2, 2]
    for output in outputs:
        for check in output["checks"]:
            assert set(check) == {"name", "status", "reason"}
    assert manifest["checks"]["required.apple"] == {
        "status": "unverified",
        "passed": 3,
        "failed": 0,
        "unverified": 1,
    }
    numeric = json.dumps({key: value for key, value in manifest.items() if key != "prose"})
    assert RUNTIME_TEXT not in numeric
    assert RUNTIME_TEXT not in json.dumps(evaluation)
    for text in ANALYST_TEXTS:
        assert text not in numeric
        assert text not in json.dumps(evaluation)


def build_examples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, dict[str, Any]]:
    """The two example manifests, written by the real evaluation under fixed ids and seeds."""
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "example-run")
    examples: dict[str, dict[str, Any]] = {}
    for name, analyst in (("scored_partial_failure", True), ("unjudged_image", False)):
        (tmp_path / name).mkdir()
        target = fresh_target(tmp_path / name)
        write_goal(
            target,
            axes=[axis("adherence", 1)],
            required_elements=["apple"],
            forbidden_elements=["text"],
        )
        outcomes = [RunOutcome("prompt-1", "success")] * 2
        if analyst:
            outcomes[1] = RunOutcome(
                "prompt-1", "error", ExecutionError("3", "KSampler", "boom", "RuntimeError")
            )
        use(monkeypatch, FakeRunSource(outcomes=outcomes))
        if analyst:
            configure_analyst(target, monkeypatch, seed_replicas=2, chain_seed=1)
        else:
            set_platform_config(target, seed_replicas=2, chain_seed=1)
        _, examples[name] = evaluated(target)
    return examples


@SETTLED_PARTIAL
def test_the_committed_consumer_examples_are_what_the_serializer_writes(
    tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    examples = build_examples(tmp_path, monkeypatch)

    if os.environ.get("UPDATE_CONSUMER_EXAMPLE"):
        EXAMPLES.mkdir(parents=True, exist_ok=True)
        for name, manifest in examples.items():
            (EXAMPLES / f"{name}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for name, manifest in examples.items():
        assert json.loads((EXAMPLES / f"{name}.json").read_text()) == manifest, name
    unjudged = examples["unjudged_image"]
    assert unjudged["analyst_skipped"]["reason"] == "analyst_not_configured"
    assert {
        (e["kind"], e["target"])
        for o in unjudged["replicas"][0]["outputs"]
        for e in o["missing_evidence"]
    } == {("analyst_not_configured", None)}
    assert examples["scored_partial_failure"]["replicas"][1]["failure"] is not None
