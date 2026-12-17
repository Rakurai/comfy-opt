"""E18: the status and manifest layout only grows.

A run written by `main` before the evaluator pipeline stays readable by the current reader, a
run written now keeps every field of that layout with its type, and the numeric part of a full
manifest holds no free text.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.run_record import LAYOUT_VERSION, ResultsManifest, RunStatus
from tests.support.analyst_endpoint import ANALYST_TEXTS, configure_analyst
from tests.support.checks import add_node, fresh_target, write_goal
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluated, use

FIXTURES = Path(__file__).parent / "fixtures" / "run_written_by_main"
RUNTIME_TEXT = "THE-RUNTIME-TEXT-9c1e"
DECODE_TEXT = "image file is truncated"


def test_a_manifest_and_status_written_by_main_are_read_by_the_current_reader() -> None:
    manifest = ResultsManifest.model_validate_json((FIXTURES / "manifest.json").read_text())
    status = RunStatus.model_validate_json((FIXTURES / "status.json").read_text())

    assert (manifest.layout_version, status.layout_version) == (1, 1)
    assert manifest.state == "complete"
    assert [o.status for o in manifest.replicas[0].outputs] == [
        "scored",
        "render_failed",
        "missing",
    ]
    assert manifest.evaluator.version == "stub-1"
    assert manifest.model_dump()["evaluator"].get("components") is None


def test_a_manifest_written_before_output_checks_reads_with_no_checks() -> None:
    manifest = ResultsManifest.model_validate_json((FIXTURES / "manifest.json").read_text())

    document = json.loads(manifest.model_dump_json())
    assert document["checks"] == {}
    assert [o["checks"] for r in document["replicas"] for o in r["outputs"]] == [[], [], []]


def test_a_manifest_reads_with_no_source_run_and_a_recorded_source_run_round_trips() -> None:
    old = ResultsManifest.model_validate_json((FIXTURES / "manifest.json").read_text())
    assert old.source_run is None
    assert json.loads(old.model_dump_json())["source_run"] is None

    recorded = {"run_id": "render-1", "path": "evaluations/render-1", "graph_sha256": None}
    document = {**json.loads(old.model_dump_json()), "source_run": recorded}
    new = ResultsManifest.model_validate(document)

    assert json.loads(new.model_dump_json())["source_run"] == recorded
    assert ResultsManifest.model_validate_json(new.model_dump_json()) == new


def additive(old: Any, new: Any, path: str = "$") -> None:
    """`new` keeps every key of `old`, recursively, and every scalar keeps its type."""
    if isinstance(old, dict):
        assert isinstance(new, dict), path
        for key, value in old.items():
            assert key in new, f"{path}.{key} was removed"
            additive(value, new[key], f"{path}.{key}")
    elif isinstance(old, list):
        assert isinstance(new, list), path
        if old and new:
            additive(old[0], new[0], f"{path}[]")
    elif old is not None and new is not None:
        assert type(old) is type(new), f"{path} changed type"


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
    error = ExecutionError("3", "KSampler", RUNTIME_TEXT, "RuntimeError", False)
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


def test_a_run_written_now_keeps_the_layout_version_and_every_field_main_wrote(
    full_run: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    _, manifest = full_run
    main = json.loads((FIXTURES / "manifest.json").read_text())

    assert len(manifest["replicas"]) == 4
    assert manifest["layout_version"] == LAYOUT_VERSION == 1
    additive(main, manifest)
    ResultsManifest.model_validate(manifest)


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
    error = ExecutionError("3", "KSampler", RUNTIME_TEXT, "RuntimeError", False)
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
