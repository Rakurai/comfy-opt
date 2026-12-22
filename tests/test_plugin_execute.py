"""R3, R4: execute renders sample 1 once, as written, and retains its evidence.

ComfyUI is the scripted fake facade. Optimus assigns the evidence directory and never assigns one
twice; the plugin refuses a directory that already holds a status record.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import SampleRecord  # type: ignore[import-not-found]

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from tests.support.plugin import (
    COMFYUI_URL,
    edit_workflow,
    execution_request,
    make_plugin,
    workflow_project,
)
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.ui import FIXTURES

SAVE = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "extra"}}


def status(evidence_dir: Path) -> dict[str, Any]:
    document = json.loads((evidence_dir / "status.json").read_text())
    assert isinstance(document, dict)
    return document


def sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def test_sample_one_submits_the_workflow_as_written(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    edit_workflow(project, lambda w: w["6"]["inputs"].update(text="a red fox"))
    source = FakeRunSource()

    make_plugin(source).execute(execution_request(project, tmp_path / "evidence"))

    assert source.submitted == [json.loads((project / "workflow.json").read_text())]
    assert "upload_reference" not in source.calls


def test_the_result_reports_one_sample_and_each_output_with_its_evidence(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"
    source = FakeRunSource(file_bytes={"ComfyUI_00001_.png": png_bytes()})

    result = make_plugin(source).execute(execution_request(project, evidence_dir))

    assert result.samples == [SampleRecord(sample_id="sample-1", index=1)]
    assert result.failures == []
    [output] = result.outputs
    assert output.output_id == "sample-1/9-0"
    assert output.sample_id == "sample-1"
    assert output.evidence.path == "outputs/sample-1/9-0/ComfyUI_00001_.png"
    assert output.evidence.media_type == "image/png"
    assert output.evidence.digest == sha256(png_bytes())
    assert (evidence_dir / output.evidence.path).read_bytes() == png_bytes()


def test_a_stored_output_read_against_its_digest_detects_a_changed_file(tmp_path: Path) -> None:
    from comfy_opt.plugin.evidence import verify_reference  # type: ignore[import-untyped]

    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"
    [output] = make_plugin().execute(execution_request(project, evidence_dir)).outputs
    stored = evidence_dir / output.evidence.path
    assert verify_reference(evidence_dir, output.evidence) == "ok"

    stored.write_bytes(png_bytes(colour=(1, 2, 3)))
    assert verify_reference(evidence_dir, output.evidence) == "mismatched"

    stored.unlink()
    assert verify_reference(evidence_dir, output.evidence) == "missing"


def test_an_output_comfyui_never_produced_keeps_a_missing_slot(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    edit_workflow(project, lambda w: w.update({"10": SAVE}))
    evidence_dir = tmp_path / "evidence"
    source = FakeRunSource(outputs={"9": ("a.png",)})

    result = make_plugin(source).execute(execution_request(project, evidence_dir))

    assert [output.output_id for output in result.outputs] == ["sample-1/9-0"]
    [fact] = result.failures
    assert fact.kind == "partial_output"
    assert fact.subject is not None
    assert fact.subject.output_id == "sample-1/10-0"
    slots = {slot["output_id"]: slot for slot in status(evidence_dir)["slots"]}
    assert slots["sample-1/10-0"]["status"] == "missing"
    assert slots["sample-1/9-0"]["status"] != "missing"


def test_a_run_with_no_output_reports_no_usable_output_as_the_candidate(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)

    result = make_plugin(FakeRunSource(outputs={})).execute(
        execution_request(project, tmp_path / "evidence")
    )

    assert result.outputs == []
    [fact] = result.failures
    assert (fact.kind, fact.responsibility) == ("no_usable_output", "candidate")


def test_two_nodes_naming_one_project_image_cause_one_upload(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    (project / "input").mkdir()
    (project / "input" / "photo.png").write_bytes(png_bytes(16, 16))
    digest = hashlib.sha256((project / "input" / "photo.png").read_bytes()).hexdigest()
    loader = {"class_type": "LoadImage", "inputs": {"image": "input/photo.png"}}
    edit_workflow(project, lambda w: w.update({"10": loader, "11": dict(loader)}))
    evidence_dir = tmp_path / "evidence"
    source = FakeRunSource()

    make_plugin(source).execute(execution_request(project, evidence_dir))

    stored = f"comfy-opt-{digest[:16]}.png"
    assert [name for _, name in source.uploads] == [stored]
    submitted = source.submitted[0]
    assert [submitted[node]["inputs"]["image"] for node in ("10", "11")] == [f"stored-{stored}"] * 2
    uploads = {entry["node_id"]: entry for entry in status(evidence_dir)["uploads"]}
    assert set(uploads) == {"10", "11"}
    assert all(entry["sha256"] == f"sha256:{digest}" for entry in uploads.values())
    assert all(entry["uploaded_as"] == f"stored-{stored}" for entry in uploads.values())


def test_a_ui_format_workflow_is_refused_before_any_render(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    (project / "workflow.json").write_bytes((FIXTURES / "t2i_ui.json").read_bytes())
    evidence_dir = tmp_path / "evidence"
    source = FakeRunSource()

    result = make_plugin(source).execute(execution_request(project, evidence_dir))

    assert result.outputs == []
    [fact] = result.failures
    assert (fact.kind, fact.responsibility) == ("invalid_candidate", "candidate")
    assert "comfy-opt import" in fact.message
    assert "submit" not in source.calls
    assert status(evidence_dir)["state"] == "failed"


def test_the_status_record_reads_complete_after_a_clean_run(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"

    make_plugin().execute(execution_request(project, evidence_dir))

    assert status(evidence_dir)["state"] == "complete"
    assert not [path for path in evidence_dir.iterdir() if path.name.startswith(".")]


def test_an_evidence_directory_is_never_reused(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    first = tmp_path / "first"
    plugin = make_plugin()
    plugin.execute(execution_request(project, first))
    before = (first / "status.json").read_bytes()

    with pytest.raises(ComfyOptError):
        plugin.execute(execution_request(project, first))

    assert (first / "status.json").read_bytes() == before
    second = tmp_path / "second"
    plugin.execute(execution_request(project, second))
    assert status(second)["state"] == "complete"


def test_an_unreachable_comfyui_is_an_infrastructure_fact_with_no_output(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"
    plugin = make_plugin(fail=ComfyUnreachableError("down"))

    result = plugin.execute(execution_request(project, evidence_dir))

    assert result.outputs == []
    [fact] = result.failures
    assert (fact.kind, fact.responsibility) == ("service_unavailable", "infrastructure")
    assert status(evidence_dir)["state"] == "failed"


def test_the_wait_for_comfyui_stays_inside_the_request_deadline(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    source = FakeRunSource()

    make_plugin(source).execute(execution_request(project, tmp_path / "e", deadline_seconds=30.0))

    assert 0 < source.timeouts[0] <= 30.0


def test_comfyui_is_reached_at_the_declared_variable_or_the_default(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    declared = make_plugin()
    fallback = make_plugin()

    declared.execute(execution_request(project, tmp_path / "a"))
    fallback.execute(execution_request(project, tmp_path / "b", environment={}))

    assert declared.connector.urls == [COMFYUI_URL]
    assert fallback.connector.urls == ["http://localhost:8188"]
