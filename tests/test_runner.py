"""R1, R2, R3, R7: the plugin runner against a scripted facade.

The runner reads the workflow, uploads project images, submits, waits, collects and records, and
interprets nothing. Faults from ComfyUI return as evidence with their phase, except a local
fault (the workflow cannot be read) and an unreachable ComfyUI at the start, which raise
before anything is submitted. The status file reads `running` after a clean run (the evaluator
completes it) and `failed` after any fault.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import RunEvidence
from comfy_opt.core.workflow_file import graph_sha256
from comfy_opt.runner import run_evaluation
from tests.support.checks import add_image_loader, add_node, fresh_target
from tests.support.png import png_bytes, truncated_png
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")


def go(
    tmp_path: Path, source: FakeRunSource, target: Path | None = None
) -> tuple[RunEvidence, RunDirectory, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    target = target or fresh_target(tmp_path)
    run = RunDirectory.create(tmp_path / "root", "r1")
    return run_evaluation(target, source, run, replicas=1), run, target


def run_replicas(
    tmp_path: Path, source: FakeRunSource, target: Path, *, replicas: int
) -> tuple[RunEvidence, RunDirectory, Path]:
    run = RunDirectory.create(tmp_path / "root", "r1")
    return run_evaluation(target, source, run, replicas=replicas), run, target


def test_several_files_from_one_node_get_successive_output_indexes(tmp_path: Path) -> None:
    source = FakeRunSource(outputs={"9": ("a.png", "b.png")})

    evidence, _, _ = go(tmp_path, source)

    outputs = evidence.replicas[0].outputs
    assert [(o.output_index, o.file) for o in outputs] == [
        (0, "outputs/replica-0/9-0/a.png"),
        (1, "outputs/replica-0/9-1/b.png"),
    ]


def test_one_output_missing_among_two_keeps_its_slot_and_the_run_stays_comparable(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    add_node(target, "20", "SaveImage", {"filename_prefix": "B"})
    source = FakeRunSource(outputs={"9": ("a.png",)})

    evidence, _, _ = go(tmp_path, source, target)

    first, second = evidence.replicas[0].outputs
    assert (first.node_id, first.decoded, first.missing) == ("9", True, False)
    assert (second.node_id, second.decoded, second.missing, second.file) == (
        "20",
        False,
        True,
        None,
    )
    assert evidence.failure is None
    assert evidence.comparable is True


def test_no_output_at_all_after_a_successful_run_is_recorded_as_an_mcp_fault(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(outputs={})

    evidence, run, _ = go(tmp_path, source)

    assert evidence.failure is not None and evidence.failure.phase == "mcp"
    assert [o.missing for o in evidence.replicas[0].outputs] == [True]
    assert evidence.comparable is False
    assert run.read_status().state == "failed"


def test_an_output_that_does_not_decode_is_kept_hashed_and_flagged(tmp_path: Path) -> None:
    source = FakeRunSource(file_bytes={"ComfyUI_00001_.png": truncated_png()})

    evidence, run, _ = go(tmp_path, source)

    [output] = evidence.replicas[0].outputs
    assert output.decoded is False and output.missing is False
    assert output.file is not None and output.sha256 and output.error
    assert (Path(evidence.run_dir) / output.file).exists()
    assert evidence.failure is not None and evidence.failure.phase == "decode"
    assert evidence.comparable is False
    assert run.read_status().state == "failed"


def test_one_undecodable_output_among_decoded_ones_is_not_a_fault(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_node(target, "20", "SaveImage", {"filename_prefix": "B"})
    source = FakeRunSource(
        outputs={"9": ("a.png",), "20": ("b.png",)}, file_bytes={"b.png": truncated_png()}
    )

    evidence, _, _ = go(tmp_path, source, target)

    assert [o.decoded for o in evidence.replicas[0].outputs] == [True, False]
    assert evidence.failure is None
    assert evidence.comparable is True


def test_a_wait_that_runs_out_is_an_mcp_fault(tmp_path: Path) -> None:
    timeout = ComfyOptError("run_timeout", "run 'prompt-1' was not done within 1s")
    source = FakeRunSource(faults={"await_completion": timeout})

    evidence, _, _ = go(tmp_path, source)

    assert evidence.failure is not None and evidence.failure.phase == "mcp"
    assert evidence.comparable is False


def test_comfyui_going_away_after_the_start_is_recorded_not_raised(tmp_path: Path) -> None:
    source = FakeRunSource(faults={"submit": ComfyUnreachableError("connection refused")})

    evidence, run, _ = go(tmp_path, source)

    assert evidence.failure is not None and evidence.failure.phase == "unreachable"
    assert source.count("logs") == 1
    assert evidence.logs is None
    assert run.read_status().state == "failed"


def test_a_project_image_the_workflow_names_is_uploaded_once(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10", "input/ref.png")
    add_image_loader(target, "11", "input/ref.png")
    add_image_loader(target, "12", "elsewhere.png")
    (target / "input").mkdir(exist_ok=True)
    (target / "input" / "ref.png").write_bytes(png_bytes(4, 4))
    digest = hashlib.sha256(png_bytes(4, 4)).hexdigest()
    source = FakeRunSource()

    evidence, _, _ = run_replicas(tmp_path, source, target, replicas=3)

    assert source.count("upload_reference") == 1
    [(uploaded_path, name)] = source.uploads
    assert uploaded_path == target / "input" / "ref.png"
    assert name == f"comfy-opt-{digest[:16]}.png"
    assert len(source.submitted) == 3
    for graph in source.submitted:
        assert graph["10"]["inputs"]["image"] == f"stored-{name}"
        assert graph["11"]["inputs"]["image"] == f"stored-{name}"
        assert graph["12"]["inputs"]["image"] == "elsewhere.png"
    assert [(r.node_id, r.image, r.sha256, r.uploaded_as) for r in evidence.references] == [
        ("10", "input/ref.png", digest, f"stored-{name}"),
        ("11", "input/ref.png", digest, f"stored-{name}"),
    ]
    assert evidence.graph_sha256 == graph_sha256(source.submitted[0])
