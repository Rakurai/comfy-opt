"""R1, R2, R3, R7: the plugin runner against a scripted facade.

The runner assembles the target, uploads references, submits, waits, collects and records, and
interprets nothing. Faults from ComfyUI return as evidence with their phase, except a local
fault (the files cannot be assembled) and an unreachable ComfyUI at the start, which raise
before anything is submitted. The status file reads `running` after a clean run (the evaluator
completes it) and `failed` after any fault.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError, ExecutionError, RunOutcome
from comfy_opt.core.assembler import graph_sha256
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import RunEvidence
from comfy_opt.runner import ReplicaSettings, run_evaluation
from tests.support.checks import (
    SECRET,
    add_image_loader,
    add_node,
    declare_slots,
    edit_surface,
    fresh_target,
    write_bindings,
    write_sidecar,
)
from tests.support.png import png_bytes, truncated_png
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")

ONE_REPLICA = ReplicaSettings(count=1, chain_seed=0, run_identity="evaluate")

FULL_RUN = [
    "check_reachable",
    "logs",
    "submit",
    "await_completion",
    "run_outputs",
    "fetch_output",
    "logs",
]


def go(
    tmp_path: Path, source: FakeRunSource, target: Path | None = None
) -> tuple[RunEvidence, RunDirectory, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    target = target or fresh_target(tmp_path)
    run = RunDirectory.create(tmp_path / "root", "r1")
    return run_evaluation(target, source, run, ONE_REPLICA), run, target


def test_a_clean_run_submits_the_assembled_graph_and_collects_the_output(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"steps": 7}))
    source = FakeRunSource()

    evidence, run, _ = go(tmp_path, source, target)

    assert source.calls == FULL_RUN
    [graph] = source.submitted
    assert graph["3"]["inputs"]["steps"] == 7
    assert evidence.failure is None
    assert evidence.comparable is True
    assert evidence.prompt_id == "prompt-1"
    assert evidence.run_id == "r1"
    assert evidence.graph_sha256 == graph_sha256(graph)
    [replica] = evidence.replicas
    [output] = replica.outputs
    assert (output.node_id, output.output_index, output.decoded, output.missing) == (
        "9",
        0,
        True,
        False,
    )
    assert output.file == "outputs/replica-0/9-0/ComfyUI_00001_.png"
    retained = Path(evidence.run_dir) / str(output.file)
    assert output.sha256 == hashlib.sha256(retained.read_bytes()).hexdigest()
    assert (output.width, output.height) == (8, 4)
    assert run.read_status().state == "running"


def test_a_seed_is_submitted_unaltered_and_recorded_as_the_run_held_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"seed": 42}))
    source = FakeRunSource()

    evidence, _, _ = go(tmp_path, source, target)

    assert source.submitted[0]["3"]["inputs"]["seed"] == 42
    assert evidence.replicas[0].seeds == {"3.seed": 42}


def test_the_same_files_submit_the_same_graph_every_time(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    first, second = FakeRunSource(), FakeRunSource()

    run_evaluation(target, first, RunDirectory.create(tmp_path / "root", "a"), ONE_REPLICA)
    run_evaluation(target, second, RunDirectory.create(tmp_path / "root", "b"), ONE_REPLICA)

    assert json.dumps(first.submitted[0]) == json.dumps(second.submitted[0])


def test_a_trusted_value_reaches_comfyui_and_is_written_nowhere(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "a {{hero}}"}))
    write_sidecar(target, trusted_variables={"hero": SECRET})
    source = FakeRunSource()

    evidence, run, _ = go(tmp_path, source, target)

    assert source.submitted[0]["6"]["inputs"]["text"] == f"a {SECRET}"
    for root in (tmp_path / "experiment", tmp_path / "root"):
        for path in root.rglob("*"):
            if path.is_file() and ".git" not in path.parts and path.name != "goal.trusted.yaml":
                assert SECRET.encode() not in path.read_bytes(), path
    assert SECRET not in evidence.model_dump_json()


def test_outputs_of_nodes_the_graph_does_not_save_are_not_collected(tmp_path: Path) -> None:
    source = FakeRunSource(outputs={"9": ("a.png",), "21": ("preview.png",)})

    evidence, _, _ = go(tmp_path, source)

    assert [o.node_id for o in evidence.replicas[0].outputs] == ["9"]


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


def test_a_graph_comfyui_rejects_is_a_submit_fault_with_its_slot_kept(tmp_path: Path) -> None:
    rejected = ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow", {"node_errors": {}})
    source = FakeRunSource(faults={"submit": rejected})

    evidence, run, _ = go(tmp_path, source)

    assert evidence.failure is not None
    assert (evidence.failure.phase, evidence.failure.code) == ("submit", "comfy_rejected")
    assert evidence.prompt_id is None
    assert [(o.node_id, o.missing) for o in evidence.replicas[0].outputs] == [("9", True)]
    assert evidence.comparable is False
    assert source.count("await_completion") == 0
    assert source.count("logs") == 1
    assert evidence.logs is None
    status = run.read_status()
    assert status.state == "failed" and status.failure is not None
    assert status.failure.phase == "submit"


def test_a_node_that_raises_is_a_runtime_fault_naming_the_node(tmp_path: Path) -> None:
    error = ExecutionError("3", "KSampler", "CUDA out of memory", "OutOfMemoryError", True)
    source = FakeRunSource(outcome=RunOutcome("prompt-1", "error", error))

    evidence, run, _ = go(tmp_path, source)

    assert evidence.failure is not None
    assert (evidence.failure.phase, evidence.failure.node_id) == ("runtime", "3")
    assert "out of memory" in evidence.failure.message
    assert evidence.prompt_id == "prompt-1"
    assert evidence.logs == source.log_text
    assert [o.missing for o in evidence.replicas[0].outputs] == [True]
    assert run.read_status().state == "failed"


def test_a_wait_that_runs_out_is_an_mcp_fault(tmp_path: Path) -> None:
    timeout = ComfyOptError("run_timeout", "run 'prompt-1' was not done within 1s")
    source = FakeRunSource(faults={"await_completion": timeout})

    evidence, _, _ = go(tmp_path, source)

    assert evidence.failure is not None and evidence.failure.phase == "mcp"
    assert evidence.comparable is False


def test_a_history_answer_the_facade_cannot_read_is_an_mcp_fault(tmp_path: Path) -> None:
    unreadable = ComfyOptError("comfy_response_unrecognized", "no history for the run")
    source = FakeRunSource(faults={"run_outputs": unreadable})

    evidence, _, _ = go(tmp_path, source)

    assert evidence.failure is not None and evidence.failure.phase == "mcp"


def test_comfyui_going_away_after_the_start_is_recorded_not_raised(tmp_path: Path) -> None:
    source = FakeRunSource(faults={"submit": ComfyUnreachableError("connection refused")})

    evidence, run, _ = go(tmp_path, source)

    assert evidence.failure is not None and evidence.failure.phase == "unreachable"
    assert source.count("logs") == 1
    assert evidence.logs is None
    assert run.read_status().state == "failed"


def test_an_unreachable_comfyui_at_the_start_raises_before_anything_is_submitted(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(faults={"check_reachable": ComfyUnreachableError("refused")})
    target = fresh_target(tmp_path)
    run = RunDirectory.create(tmp_path / "root", "r1")

    with pytest.raises(ComfyUnreachableError):
        run_evaluation(target, source, run, ONE_REPLICA)

    assert source.calls == ["check_reachable"]
    status = run.read_status()
    assert status.state == "failed" and status.failure is not None
    assert status.failure.phase == "unreachable"


def test_an_unreachable_comfyui_while_collecting_keeps_a_missing_slot_for_every_unreached_node(
    tmp_path: Path,
) -> None:
    class DropsOnSecondFetch(FakeRunSource):
        def fetch_output(self, ref: Any, dest_dir: Path) -> Path:
            if self.count("fetch_output") == 1:
                self._enter("fetch_output")
                raise ComfyUnreachableError("connection lost")
            return super().fetch_output(ref, dest_dir)

    target = fresh_target(tmp_path)
    add_node(target, "20", "SaveImage", {"filename_prefix": "B"})
    add_node(target, "21", "SaveImage", {"filename_prefix": "C"})
    source = DropsOnSecondFetch(outputs={"9": ("a.png",), "20": ("b.png",), "21": ("c.png",)})

    evidence, run, _ = go(tmp_path, source, target)

    assert evidence.failure is not None and evidence.failure.phase == "unreachable"
    outputs = evidence.replicas[0].outputs
    assert [(o.node_id, o.missing) for o in outputs] == [("9", False), ("20", True), ("21", True)]
    assert run.read_status().state == "failed"


def test_logs_are_recorded_when_given_and_their_absence_is_not_an_empty_capture(
    tmp_path: Path,
) -> None:
    given, _, _ = go(tmp_path / "a", FakeRunSource(logs="line one"))
    empty, _, _ = go(tmp_path / "b", FakeRunSource(logs=""))
    absent, _, _ = go(tmp_path / "c", FakeRunSource(logs=None))

    assert (given.logs, empty.logs, absent.logs) == ("line one", "", None)


def test_a_bound_reference_is_uploaded_before_submission_wired_and_recorded(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/ref.png", "The composition to match"))
    (target / "input").mkdir(exist_ok=True)
    (target / "input" / "ref.png").write_bytes(png_bytes(4, 4))
    digest = hashlib.sha256(png_bytes(4, 4)).hexdigest()
    source = FakeRunSource()

    evidence, _, _ = go(tmp_path, source, target)

    assert source.calls == [
        "check_reachable",
        "upload_reference",
        *FULL_RUN[1:],
    ]
    [(uploaded_path, name)] = source.uploads
    assert uploaded_path == target / "input" / "ref.png"
    assert name == f"comfy-opt-{digest[:16]}.png"
    assert source.submitted[0]["10"]["inputs"]["image"] == f"stored-{name}"
    [record] = evidence.references
    assert (record.slot, record.node_id, record.image) == ("reference", "10", "input/ref.png")
    assert (record.sha256, record.uploaded_as) == (digest, f"stored-{name}")
    assert evidence.graph_sha256 == graph_sha256(source.submitted[0])


def test_a_bound_file_that_is_missing_fails_before_any_call_to_comfyui(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/gone.png", "p"))
    source = FakeRunSource()
    run = RunDirectory.create(tmp_path / "root", "r1")

    with pytest.raises(ComfyOptError) as raised:
        run_evaluation(target, source, run, ONE_REPLICA)

    assert raised.value.code == "invalid_bindings"
    assert source.calls == []
    status = run.read_status()
    assert status.state == "failed" and status.failure is not None
    assert (status.failure.phase, status.failure.code) == (None, "invalid_bindings")


def test_an_unresolved_reference_fails_before_any_call_to_comfyui(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "{{nobody}}"}))
    source = FakeRunSource()
    run = RunDirectory.create(tmp_path / "root", "r1")

    with pytest.raises(ComfyOptError) as raised:
        run_evaluation(target, source, run, ONE_REPLICA)

    assert raised.value.code == "unresolved_reference"
    assert source.calls == []
    assert run.read_status().state == "failed"


def test_the_failure_the_runner_records_never_carries_inputs_of_the_failed_node(
    tmp_path: Path,
) -> None:
    error = ExecutionError("3", "KSampler", "boom", None, False)
    source = FakeRunSource(outcome=RunOutcome("prompt-1", "error", error))
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "a {{hero}}"}))
    write_sidecar(target, trusted_variables={"hero": SECRET})

    evidence, run, _ = go(tmp_path, source, target)

    blobs: list[Any] = [evidence.model_dump_json(), (run.path / "status.json").read_text()]
    assert all(SECRET not in blob for blob in blobs)


# An iteration runs in a worktree, which holds tracked files only, and records an unreachable
# start as evidence so the iteration takes the failure path instead of ending the chain.


def test_an_unreachable_start_can_be_recorded_as_evidence_instead_of_raised(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(faults={"check_reachable": ComfyUnreachableError("refused")})
    target = fresh_target(tmp_path)
    run = RunDirectory.create(tmp_path / "root", "r1")

    evidence = run_evaluation(target, source, run, ONE_REPLICA, raise_when_unreachable=False)

    assert source.calls == ["check_reachable"]
    assert evidence.failure is not None and evidence.failure.phase == "unreachable"
    assert evidence.comparable is False
    assert evidence.logs is None and evidence.prompt_id is None
    assert [(o.node_id, o.missing) for o in evidence.replicas[0].outputs] == [("9", True)]
    status = run.read_status()
    assert status.state == "failed" and status.failure is not None
    assert status.failure.phase == "unreachable"


def test_a_local_fault_still_raises_when_an_unreachable_start_is_recorded(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "a {{hero}}"}))
    run = RunDirectory.create(tmp_path / "root", "r1")

    with pytest.raises(ComfyOptError) as raised:
        run_evaluation(target, FakeRunSource(), run, ONE_REPLICA, raise_when_unreachable=False)

    assert raised.value.code == "unresolved_reference"


def test_the_sidecar_is_read_from_the_chains_checkout_when_the_worktree_lacks_it(
    tmp_path: Path,
) -> None:
    checkout = fresh_target(tmp_path)
    edit_surface(checkout, "prompts.yaml", lambda doc: doc["6"].update({"text": "a {{hero}}"}))
    write_sidecar(checkout, trusted_variables={"hero": SECRET})
    worktree = tmp_path / "worktree"
    shutil.copytree(checkout, worktree, ignore=shutil.ignore_patterns("goal.trusted.yaml", ".git"))
    source = FakeRunSource()
    run = RunDirectory.create(tmp_path / "root", "r1")

    evidence = run_evaluation(worktree, source, run, ONE_REPLICA, trusted_dir=checkout)

    assert source.submitted[0]["6"]["inputs"]["text"] == f"a {SECRET}"
    assert evidence.failure is None
    assert not (worktree / "goal.trusted.yaml").exists()
