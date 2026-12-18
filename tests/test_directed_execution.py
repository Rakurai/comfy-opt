"""Rendering one reviewed change once on a scripted ComfyUI service, and reopening its evidence.

The reviewed change is a subtle tint, an exact edit that touches no file, on the recorded
text-to-image graph with a tint node and one bound reference image. The scripted service counts
what it accepted, so "one submission" and "no second enqueue" are read from the server, not from
the code under test. The entry points are provisional: `tests.support.execution.Driver` is the one
place that names them.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import SetControl
from comfy_opt.comfy_client import ComfyUnreachableError, OutputRef
from comfy_opt.core.assembler import assemble_target, graph_sha256
from tests.support.execution import (
    REFERENCE_BYTES,
    TINT,
    Driver,
    Enqueue,
    Ids,
    Interrupted,
    ScriptedComfy,
    Seen,
    product,
)
from tests.support.png import png_bytes
from tests.support.proposals import commit_parent, set_surface
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

SECOND = Ids("op-2", "iter-2", "attempt-2")
THIRD = Ids("op-3", "iter-3", "attempt-3")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def move_base(driver: Driver) -> None:
    set_surface(driver.target, "sampler.yaml", "3", cfg=7)
    commit_parent(driver.target)


def change_input(driver: Driver) -> None:
    (driver.target / "input" / "ref.png").write_bytes(b"\x89PNG another image")


def lose_checkpoint(driver: Driver) -> None:
    driver.service.checkpoints = ("another.safetensors",)


# Nothing is submitted without current, matching authority


@pytest.mark.parametrize(
    ("approval", "tamper", "dispatch_with", "edits"),
    [
        pytest.param(
            "new",
            None,
            None,
            (SetControl(node_id="3", key="cfg", value=5),),
            id="invalid_candidate",
        ),
        pytest.param(None, None, None, (TINT,), id="no_approval"),
        pytest.param("new", move_base, None, (TINT,), id="base_moved"),
        pytest.param("new", change_input, None, (TINT,), id="input_changed"),
        pytest.param("new", lose_checkpoint, None, (TINT,), id="resource_gone"),
        pytest.param(
            "new", None, {"edits": (SetControl(node_id="20", key="strength", value=0.9),)},
            (TINT,),
            id="modified",
        ),
        pytest.param("new", None, {"scope": ("20", "3")}, (TINT,), id="scope_widened"),
        pytest.param("new", None, {"scope": ()}, (TINT,), id="scope_absent"),
        pytest.param("new", None, {"seeds": ({"3.seed": 43},)}, (TINT,), id="seeds_changed"),
        pytest.param(
            "new",
            None,
            {"replicas": 2, "seeds": ({"3.seed": 42}, {"3.seed": 43})},
            (TINT,),
            id="more_replicas",
        ),
        pytest.param("new", None, {"budget": 2}, (TINT,), id="budget_raised"),
    ],
)
def test_a_changed_or_missing_authority_submits_nothing_and_says_why(
    tmp_path: Path,
    approval: Any,
    tamper: Callable[[Driver], None] | None,
    dispatch_with: Mapping[str, Any] | None,
    edits: tuple[SetControl, ...],
) -> None:
    driver = Driver(tmp_path)

    seen = driver.run(approval=approval, tamper=tamper, dispatch_with=dispatch_with, edits=edits)

    assert seen.state == "refused"
    assert seen.objections and all(seen.objections)
    assert driver.service.enqueue_calls == 0 and driver.service.submissions == 0


def test_a_review_blocked_by_a_missing_resource_cannot_be_approved_into_a_submission(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(checkpoints=("another.safetensors",)))

    seen = driver.run()

    assert seen.state == "refused"
    assert driver.service.enqueue_calls == 0


# One approved replica is one submission of the exact graph


def test_the_tint_renders_with_one_enqueue_of_the_reviewed_graph_and_leaves_the_source_alone(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    head = git(driver.target, "rev-parse", "HEAD")
    expected = assemble_target(driver.target)

    seen = driver.run()

    assert seen.state == "completed"
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1
    job = driver.service.accepted[0]
    assert seen.prompt_id == job.prompt_id
    wanted = copy.deepcopy(expected)
    wanted["20"]["inputs"]["strength"] = 0.15  # the reviewed tint
    wanted["3"]["inputs"]["seed"] = 42  # the approved seed
    submitted = copy.deepcopy(job.graph)
    assert submitted.pop("11")["class_type"] == "LoadImage"  # the uploaded reference
    del wanted["11"]
    assert submitted == wanted
    assert git(driver.target, "status", "--porcelain") == ""
    assert git(driver.target, "rev-parse", "HEAD") == head


# A lost acknowledgement or a dead process never causes a second enqueue


def test_a_process_that_dies_before_the_server_accepts_is_uncertain_and_never_repeats(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("die_before_accept",)))

    died = driver.run()
    first = driver.reopen()
    again = driver.reopen()

    assert died.state == "interrupted"
    for seen in (first, again):
        assert seen.state == "uncertain"
        assert (seen.operation_id, seen.iteration_id, seen.attempt_id) == (
            "op-1", "iter-1", "attempt-1",
        )
        assert seen.prompt_id is None
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 0


def test_a_lost_acknowledgement_is_uncertain_and_reopening_never_enqueues_again(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("lose_acknowledgement",)))

    lost = driver.run()
    reopened = driver.reopen()

    assert lost.state == "uncertain"
    assert reopened.state == "uncertain"
    assert reopened.prompt_id is None
    assert driver.service.submissions == 1  # the server did take it
    assert driver.service.enqueue_calls == 1  # and nobody asked twice


def test_a_process_that_dies_after_the_acknowledgement_resumes_the_same_job(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(die_on_first_await=True))

    died = driver.run()
    reopened = driver.reopen()

    assert died.state == "interrupted"
    receipt = driver.service.accepted[0].prompt_id
    assert reopened.state == "completed"
    assert reopened.prompt_id == receipt
    assert [slot.status for slot in reopened.slots] == ["verified"]
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1


def test_a_job_the_server_no_longer_knows_is_uncertain_and_not_run_again(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(die_on_first_await=True))
    driver.run()
    driver.service.forget_jobs()

    reopened = driver.reopen()

    assert reopened.state == "uncertain"
    assert reopened.prompt_id == driver.service.accepted[0].prompt_id
    assert driver.service.enqueue_calls == 1


# Durable evidence is finished before any assessment and reopens without the checkout


def test_the_evidence_reopens_with_no_checkout_server_or_evaluator(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    head = git(driver.target, "rev-parse", "HEAD")
    ran = driver.run()
    job = driver.service.accepted[0]
    rendered = driver.service.rendered(job.prompt_id)
    shutil.rmtree(driver.target)

    seen = driver.reopen(with_service=False)

    assert seen.state == "completed"
    assert (seen.operation_id, seen.iteration_id, seen.attempt_id) == (
        "op-1", "iter-1", "attempt-1",
    )
    assert seen.prompt_id == job.prompt_id == ran.prompt_id
    assert seen.graph_sha256 == graph_sha256(job.graph)
    assert seen.controls == {"20.strength": 0.15}
    assert seen.base == head and seen.candidate
    assert seen.inputs == {"subject": sha256(REFERENCE_BYTES)}
    assert seen.seeds == ({"3.seed": 42},)
    (slot,) = seen.slots
    assert (slot.node_id, slot.replica, slot.status) == ("9", 0, "verified")
    assert (slot.width, slot.height, slot.sha256) == (8, 4, sha256(rendered))
    assert slot.file is not None and slot.path is not None
    assert not Path(slot.file).is_absolute() and ".." not in Path(slot.file).parts
    assert driver.store in slot.path.parents and slot.path.read_bytes() == rendered


@pytest.mark.parametrize("damage", ["missing", "altered"])
def test_missing_or_altered_bytes_are_reported_and_never_replaced(
    tmp_path: Path, damage: str
) -> None:
    driver = Driver(tmp_path)
    driver.run()
    (slot,) = driver.reopen(with_service=False).slots
    assert slot.path is not None
    if damage == "missing":
        slot.path.unlink()
    else:
        slot.path.write_bytes(b"not what was rendered")

    (after,) = driver.reopen(with_service=False).slots

    assert after.status == damage
    assert after.sha256 == slot.sha256  # the recorded digest, not the file now there
    assert driver.service.enqueue_calls == 1


def test_partial_output_is_kept_and_the_failed_slot_is_a_gap_after_checkout_removal(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(withhold={"12"}), savers=2)
    ran = driver.run()
    shutil.rmtree(driver.target)

    seen = driver.reopen(with_service=False)

    assert ran.state == seen.state == "completed"  # one image is a result, the gap is said
    by_node = {s.node_id: s for s in seen.slots}
    assert {n: s.status for n, s in by_node.items()} == {"12": "gap", "9": "verified"}
    gap, kept = by_node["12"], by_node["9"]
    assert gap.file is None and gap.path is None and gap.sha256 is None
    assert kept.path is not None and kept.path.read_bytes()


@pytest.mark.parametrize("damage", ["missing", "altered"])
def test_one_damaged_image_of_two_is_named_and_the_other_stays_verified(
    tmp_path: Path, damage: str
) -> None:
    driver = Driver(tmp_path, savers=2)
    driver.run()
    shutil.rmtree(driver.target)
    first, second = sorted(driver.reopen(with_service=False).slots, key=lambda s: s.node_id)
    assert first.path is not None
    if damage == "missing":
        first.path.unlink()
    else:
        first.path.write_bytes(b"swapped")

    after = driver.reopen(with_service=False)

    assert after.state == "completed"  # the run succeeded; its bytes are what went wrong
    hurt, whole = sorted(after.slots, key=lambda s: s.node_id)
    assert (hurt.node_id, hurt.status, hurt.sha256) == (first.node_id, damage, first.sha256)
    assert (whole.status, whole.path) == ("verified", second.path)


def test_known_failure_unavailable_receipt_and_lost_bytes_are_three_different_answers(
    tmp_path: Path,
) -> None:
    for name in "abc":
        (tmp_path / name).mkdir()
    failed = Driver(tmp_path / "a", ScriptedComfy(runtime_error_at={0}))
    failed.run()
    lost = Driver(tmp_path / "b", ScriptedComfy(enqueue=("lose_acknowledgement",)))
    lost.run()
    damaged = Driver(tmp_path / "c")
    damaged.run()
    (slot,) = damaged.reopen(with_service=False).slots
    assert slot.path is not None
    slot.path.unlink()

    seen = [d.reopen(with_service=False) for d in (failed, lost, damaged)]

    assert [s.state for s in seen] == ["failed", "uncertain", "completed"]
    assert seen[0].failure is not None and seen[0].prompt_id is not None
    assert seen[1].failure is None and seen[1].prompt_id is None
    assert seen[2].failure is None and [s.status for s in seen[2].slots] == ["missing"]


def test_a_record_copied_from_another_attempt_is_refused_before_any_query(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(die_on_first_await=True))
    driver.run()  # op-1 is acknowledged and still waiting: reopening would query its job
    driver.run(SECOND)
    shutil.copy(
        driver.store / "op-2" / "iter-2" / "attempt-2" / "dispatch.json",
        driver.store / "op-1" / "iter-1" / "attempt-1" / "dispatch.json",
    )
    queried: list[str] = []
    wait = driver.service.await_completion

    def counted(prompt_id: str, **kwargs: Any) -> Any:
        queried.append(prompt_id)
        return wait(prompt_id, **kwargs)

    driver.service.await_completion = counted  # type: ignore[method-assign]

    seen = driver.reopen()

    assert seen.state == "refused" and seen.objections
    assert seen.operation_id is None and seen.prompt_id is None
    assert queried == [] and driver.service.enqueue_calls == 2


def test_a_file_that_belongs_to_another_attempt_is_not_this_attempts_evidence(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, savers=2)
    driver.run()
    driver.run(SECOND)  # the same graph renders the same bytes under another attempt
    elsewhere = {s.node_id: s for s in driver.reopen(SECOND, with_service=False).slots}
    record = driver.store / "op-1" / "iter-1" / "attempt-1" / "dispatch.json"
    data = json.loads(record.read_text("utf-8"))
    hijacked = data["outputs"][0]["node_id"]
    other = elsewhere[hijacked].file
    assert other is not None
    data["outputs"][0]["file"] = f"../../../{other}"
    assert data["outputs"][0]["sha256"] == elsewhere[hijacked].sha256
    record.write_text(json.dumps(data), "utf-8")

    seen = {s.node_id: s for s in driver.reopen(with_service=False).slots}

    assert seen[hijacked].status != "verified"
    assert seen[hijacked].path is None
    assert seen[hijacked].sha256 == elsewhere[hijacked].sha256  # the recorded digest still
    (kept,) = (s for n, s in seen.items() if n != hijacked)
    assert kept.status == "verified" and kept.path is not None
    assert driver.store / "op-1" / "iter-1" / "attempt-1" in kept.path.parents


def test_the_same_operation_cannot_be_submitted_again_under_other_iteration_or_attempt_names(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    driver.run()

    for alias in (Ids("op-1", "iter-2", "attempt-1"), Ids("op-1", "iter-1", "attempt-2")):
        again = driver.run(alias)
        assert again.state == "refused" and again.objections

    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1
    assert [s.status for s in driver.reopen().slots] == ["verified"]


def test_a_rerun_never_writes_into_the_earlier_operations_directory(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    first = driver.run()
    (slot,) = first.slots
    assert slot.path is not None
    before = {p: p.read_bytes() for p in (driver.store / "op-1").rglob("*") if p.is_file()}

    second = driver.run(SECOND)

    assert second.state == "completed"
    assert {p: p.read_bytes() for p in before} == before


# An intentional rerun and a retry are new work that leaves earlier evidence readable


def test_an_unchanged_rerun_with_new_authority_has_distinct_evidence_and_the_old_stays(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    first = driver.run()

    second = driver.run(SECOND)

    assert (first.state, second.state) == ("completed", "completed")
    assert driver.service.submissions == 2
    assert first.prompt_id != second.prompt_id
    assert first.graph_sha256 == second.graph_sha256
    (one,), (two,) = first.slots, second.slots
    assert one.sha256 == two.sha256  # identical bytes
    assert one.path != two.path  # retained at distinct full paths, whatever the basenames
    assert [s.status for s in driver.reopen().slots] == ["verified"]
    assert [s.status for s in driver.reopen(SECOND).slots] == ["verified"]


def test_an_earlier_approval_cannot_authorize_a_second_render(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    first = driver.run()

    again = driver.run(THIRD, approval=first.approval)

    assert again.state == "refused" and again.objections
    assert driver.service.submissions == 1


def test_a_failed_baseline_keeps_its_failure_and_a_new_attempt_leaves_it_readable(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(runtime_error_at={0}))

    failed = driver.run()
    retry = driver.run(SECOND)
    reopened_failure = driver.reopen(with_service=False)

    assert failed.state == "failed" and failed.failure is not None
    assert "out of memory" in failed.failure and "KSampler" in failed.failure
    assert [slot.status for slot in failed.slots] == ["gap"]  # no image, said so
    assert retry.state == "completed"
    assert reopened_failure.state == "failed"
    assert reopened_failure.failure == failed.failure
    assert driver.service.submissions == 2


# Replaying one request recovers it and never enqueues again

@pytest.mark.parametrize(
    "script", ["accept", "lose_acknowledgement", "die_before_accept"]
)
def test_the_same_approval_replays_the_recorded_attempt_without_a_second_enqueue(
    tmp_path: Path, script: Enqueue
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=(script,)))
    first = driver.run()

    replay = driver.run(approval=first.approval)

    assert replay.state == ("completed" if script == "accept" else "uncertain")
    assert replay.prompt_id == first.prompt_id
    assert driver.service.enqueue_calls == 1


def test_a_replay_that_changes_the_recorded_request_is_refused(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    first = driver.run()
    record = driver.store / "op-1" / "iter-1" / "attempt-1" / "dispatch.json"
    held = json.loads(record.read_text())
    held["request_sha256"] = "0" * 64
    record.write_text(json.dumps(held))

    replay = driver.run(approval=first.approval)

    assert replay.state == "refused" and replay.objections
    assert driver.service.enqueue_calls == 1


def test_concurrent_calls_with_one_approval_enqueue_once(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    approval = product().approve(driver.candidate(), **Ids().kwargs(), **driver.request())

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: driver.run(approval=approval), range(4)))

    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1
    assert {r.state for r in results} <= {"completed", "uncertain"}
    assert "completed" in {r.state for r in results}


def test_an_explicit_rejection_is_a_failed_attempt_and_not_uncertain(tmp_path: Path) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("reject",)))

    rejected = driver.run()
    reopened = driver.reopen(with_service=False)

    assert rejected.state == reopened.state == "failed"
    assert reopened.failure is not None and "refused" in reopened.failure
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 0


def test_the_service_receives_the_approved_bytes_staged_for_it(tmp_path: Path) -> None:
    driver = Driver(tmp_path)

    driver.run()

    assert driver.service.uploaded == [REFERENCE_BYTES]


def test_a_goal_free_target_runs_once_with_nothing_to_upload(tmp_path: Path) -> None:
    driver = Driver(tmp_path, reference=False)

    seen = driver.run()

    assert seen.state == "completed" and seen.inputs == {}
    assert driver.service.uploads == []
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1
    assert [s.status for s in seen.slots] == ["verified"]
    assert seen.seeds == ({"3.seed": 42},)


# Observers reading one accepted job while it is being recovered

OVERLAP_IDS = Ids()


class FetchingComfy(ScriptedComfy):
    """A scripted service whose every fetch returns a different valid image, and that lets a
    scripted event happen as a fetch begins, so an overlap needs no threads and no timing."""

    def __init__(self) -> None:
        super().__init__()
        self.as_fetch_begins: Callable[[], None] | None = None
        self.fetches = 0

    def fetch_output(self, ref: Any, dest_dir: Path) -> Path:
        event, self.as_fetch_begins = self.as_fetch_begins, None
        if event is not None:
            event()
        self.fetches += 1
        path = super().fetch_output(ref, dest_dir)
        path.write_bytes(png_bytes(8, 4, (self.fetches, 0, 0)))
        return path


def test_a_reader_arriving_while_recovery_is_active_reads_pending_and_settles_nothing(
    tmp_path: Path,
) -> None:
    service = FetchingComfy()
    driver = Driver(tmp_path, service)
    service.die_on_first_await = True
    driver.run()  # acknowledged, then the process died
    during: list[Seen] = []
    service.as_fetch_begins = lambda: during.append(driver.reopen())

    recovered = driver.reopen()
    after = driver.reopen(with_service=False)

    assert [seen.state for seen in during] == ["uncertain"]
    assert recovered.state == after.state == "completed"
    assert [s.status for s in recovered.slots] == [s.status for s in after.slots] == ["verified"]
    assert driver.service.enqueue_calls == 1


def test_an_interrupted_recovery_does_not_hold_the_attempt_against_the_next_reader(
    tmp_path: Path,
) -> None:
    service = FetchingComfy()
    driver = Driver(tmp_path, service)
    service.die_on_first_await = True
    driver.run()

    def die() -> None:
        raise Interrupted

    service.as_fetch_begins = die
    with pytest.raises(Interrupted):
        driver.reopen()
    later = driver.reopen()
    after = driver.reopen(with_service=False)

    assert later.state == after.state == "completed"
    assert [s.status for s in after.slots] == ["verified"]
    assert driver.service.enqueue_calls == 1


def test_a_stale_reader_resumes_after_another_recovery_settled_and_neither_fetches_nor_overwrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = FetchingComfy()
    driver = Driver(tmp_path, service)
    service.die_on_first_await = True
    driver.run()
    module = product()
    real_recovering = module._recovering
    settled: list[Seen] = []

    def recovering_after_another_recovery(run: Any) -> Any:
        # This reader has already read the pending record; another recovery finishes before it
        # gets the hold, once, and then it proceeds.
        monkeypatch.setattr(module, "_recovering", real_recovering)
        settled.append(driver.reopen())
        return real_recovering(run)

    monkeypatch.setattr(module, "_recovering", recovering_after_another_recovery)

    stale = driver.reopen()

    (first,) = settled
    (settled_slot,) = first.slots
    (stale_slot,) = stale.slots
    assert first.state == stale.state == "completed"
    assert service.fetches == 1  # the stale reader did not fetch again
    assert stale_slot.sha256 == settled_slot.sha256
    assert stale_slot.path is not None and settled_slot.path is not None
    assert stale_slot.path.read_bytes() == png_bytes(8, 4, (1, 0, 0))  # first fetch's bytes stand
    assert driver.service.enqueue_calls == 1


# An image retained before the fetch failed stays the evidence; recovery fills only the gap


class InterruptedFetchComfy(ScriptedComfy):
    """A scripted service whose second fetch is lost to the wire. Every fetch that does arrive
    returns a different valid image, so a retained image replaced by a later fetch is visible."""

    def __init__(self) -> None:
        super().__init__()
        self.fetches = 0
        self.lose_fetch_at: int | None = 2

    def fetch_output(self, ref: Any, dest_dir: Path) -> Path:
        self.fetches += 1
        if self.fetches == self.lose_fetch_at:
            raise ComfyUnreachableError("the connection dropped during the fetch")
        path = super().fetch_output(ref, dest_dir)
        path.write_bytes(png_bytes(8, 4, (self.fetches, 0, 0)))
        return path


def test_recovery_keeps_the_image_retained_before_a_fetch_failed_and_fills_only_the_gap(
    tmp_path: Path,
) -> None:
    service = InterruptedFetchComfy()
    driver = Driver(tmp_path, service, savers=2)

    interrupted = driver.run()
    kept = [s for s in interrupted.slots if s.status == "verified"]
    assert interrupted.state == "uncertain" and len(kept) == 1  # one image retained, one not
    (original,) = kept
    assert original.path is not None
    original_bytes = original.path.read_bytes()
    shutil.rmtree(driver.target)

    recovered = driver.reopen()

    by_node = {s.node_id: s for s in recovered.slots}
    assert recovered.state == "completed"
    assert [s.status for s in by_node.values()] == ["verified", "verified"]
    again = by_node[original.node_id]
    assert (again.path, again.sha256) == (original.path, original.sha256)
    assert again.path is not None and again.path.read_bytes() == original_bytes
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1


def test_a_second_interruption_keeps_the_image_retained_by_the_first_attempt(
    tmp_path: Path,
) -> None:
    service = InterruptedFetchComfy()
    driver = Driver(tmp_path, service, savers=2)
    (original,) = [s for s in driver.run().slots if s.status == "verified"]
    assert original.path is not None
    original_bytes = original.path.read_bytes()
    shutil.rmtree(driver.target)

    service.lose_fetch_at = service.fetches + 1  # the recovery's only fetch is lost too
    again = driver.reopen()
    assert again.state == "uncertain"
    (still,) = [s for s in again.slots if s.status == "verified"]
    assert (still.path, still.sha256) == (original.path, original.sha256)
    assert still.path is not None and still.path.read_bytes() == original_bytes

    service.lose_fetch_at = None
    settled = driver.reopen()
    assert settled.state == "completed"
    assert [s.status for s in settled.slots] == ["verified", "verified"]
    assert {s.node_id: s.sha256 for s in settled.slots}[original.node_id] == original.sha256
    assert service.enqueue_calls == 1


class ThreeImagesOneSaver(InterruptedFetchComfy):
    """One saver lists three images on the first query and a single image on every later one; the
    third fetch is lost to the wire."""

    def __init__(self) -> None:
        super().__init__()
        self.lose_fetch_at = 3
        self.queries = 0

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]:
        self.queries += 1
        (slot,) = super().run_outputs(prompt_id)
        count = 3 if self.queries == 1 else 1
        return tuple(
            OutputRef(slot.node_id, "images", "", f"{prompt_id}__{n}.png", "output")
            for n in range(count)
        )


def test_a_recovery_listing_fewer_images_keeps_the_known_slots_and_proves_nothing(
    tmp_path: Path,
) -> None:
    service = ThreeImagesOneSaver()
    driver = Driver(tmp_path, service, savers=1)

    interrupted = driver.run()
    assert interrupted.state == "uncertain"
    assert [s.status for s in interrupted.slots] == ["verified", "verified", "gap"]
    first_two = [(s.path, s.sha256) for s in interrupted.slots[:2]]

    again = driver.reopen()  # the server now lists one image of the three it listed before
    assert again.state == "uncertain"
    assert [s.status for s in again.slots] == ["verified", "verified", "gap"]
    assert [(s.path, s.sha256) for s in again.slots[:2]] == first_two
    assert service.enqueue_calls == 1
