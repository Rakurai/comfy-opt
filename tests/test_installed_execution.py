"""One authorized change, run by the installed engine through the real platform, offline.

The engine is Optimus's own `review` and `run`. The platform is `ComfyOptPlatformAdapter` itself,
connected to the scripted ComfyUI service of `tests.support.execution`, which counts what it
accepted independently of any record. Optimus owns authorization, the operation and its history,
so these cases read what the platform adds: the one submission per replica and its receipt, what
is retained before any assessment, and what a person reads back with no checkout or service.
Evidence is read from the retained leaf (`comfy_opt.retained`).
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from clo.core.directed import DirectedError, review

from comfy_opt.core.assembler import assemble_target, graph_sha256
from comfy_opt.retained import RetainedError, read
from tests.support.assessment import RecordingCritic, assess, criteria, files, survivors
from tests.support.attempts import drifted
from tests.support.execution import (
    REFERENCE_BYTES,
    TINT_REQUEST,
    Driver,
    Ids,
    ScriptedComfy,
    Seen,
)
from tests.support.proposals import commit_parent, set_surface
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# One submission of exactly the reviewed graph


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
    assert seen.receipts == ((0, job.prompt_id, "accepted"),)
    wanted = copy.deepcopy(expected)
    wanted["20"]["inputs"]["strength"] = 0.15  # the reviewed tint
    wanted["3"]["inputs"]["seed"] = 42  # the pinned seed
    submitted = copy.deepcopy(job.graph)
    assert submitted.pop("11")["class_type"] == "LoadImage"  # the uploaded reference
    del wanted["11"]
    assert submitted == wanted
    assert driver.service.uploaded == [REFERENCE_BYTES]  # the reviewed bytes, staged for upload
    assert git(driver.target, "status", "--porcelain") == ""
    assert git(driver.target, "rev-parse", "HEAD") == head
    driver.assert_no_checkout()


def test_a_target_with_no_reference_runs_once_with_nothing_to_upload(tmp_path: Path) -> None:
    driver = Driver(tmp_path, reference=False)

    seen = driver.run()

    assert seen.state == "completed"
    assert driver.service.uploads == []
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1
    assert [s.status for s in driver.reopen().slots] == ["verified"]


def test_a_pinned_seed_of_zero_is_submitted_and_reported_as_zero(tmp_path: Path) -> None:
    driver = Driver(tmp_path, seed=0)

    seen = driver.run()

    assert seen.state == "completed"
    assert driver.service.accepted[0].graph["3"]["inputs"]["seed"] == 0
    assert seen.iteration is not None
    attempt = seen.iteration.attempts[-1]
    assert [(s.replica, s.location, s.value) for s in attempt.seeds] == [(0, "3.seed", 0)]
    assert attempt.reported_seed == {"3.seed": 0}


def test_each_drawn_replica_is_one_submission_with_its_own_receipt_and_seed(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, seed=None)

    seen = driver.run()

    assert seen.state == "completed"
    replicas = len(driver.service.accepted)
    assert replicas > 1 and driver.service.enqueue_calls == replicas
    assert [r for r, _, _ in seen.receipts] == list(range(replicas))
    assert {job for _, job, _ in seen.receipts} == {j.prompt_id for j in driver.service.accepted}
    assert seen.iteration is not None
    seeds = {s.replica: s.value for s in seen.iteration.attempts[-1].seeds}
    assert len(seeds) == replicas == len(set(seeds.values()))  # a different draw for each
    assert {j.graph["3"]["inputs"]["seed"] for j in driver.service.accepted} == set(seeds.values())
    assert [s.status for s in driver.reopen().slots] == ["verified"] * replicas


# Nothing is submitted without current, matching authority


def move_base(driver: Driver) -> None:
    set_surface(driver.target, "sampler.yaml", "3", cfg=7)
    commit_parent(driver.target)


def change_input(driver: Driver) -> None:
    (driver.target / "input" / "ref.png").write_bytes(b"\x89PNG another image")


def lose_checkpoint(driver: Driver) -> None:
    driver.service.checkpoints = ("another.safetensors",)


@pytest.mark.parametrize(
    "tamper",
    [
        pytest.param(move_base, id="base_moved"),
        pytest.param(change_input, id="input_changed"),
        pytest.param(lose_checkpoint, id="resource_gone"),
    ],
)
def test_a_world_that_changed_after_the_review_submits_nothing(
    tmp_path: Path, tamper: Any
) -> None:
    driver = Driver(tmp_path)

    seen = driver.run(tamper=tamper)

    assert seen.state == "refused" and seen.objections
    assert driver.service.enqueue_calls == 0 and driver.service.uploads == []


def test_a_review_blocked_by_a_missing_resource_cannot_be_run(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    driver.service.checkpoints = ("another.safetensors",)

    reviewed = driver.review()
    seen = driver.run(reviewed=reviewed)

    assert [b.code for b in reviewed.blockers] == ["missing_resource"]
    assert seen.state == "refused" and seen.objections
    assert driver.service.enqueue_calls == 0


# A lost acknowledgement or a dead process never causes a second enqueue


def test_a_process_that_dies_before_the_server_accepts_is_uncertain_and_never_repeats(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("die_before_accept",)))

    died = driver.run()
    again = driver.run()  # the same request replays the retained attempt
    reopened = driver.reopen()

    assert died.state == "interrupted"
    assert again.state == "uncertain"
    assert reopened.state == "uncertain" and reopened.prompt_id is None
    assert reopened.receipts == ((0, None, "intent"),)  # the intent was durable before the enqueue
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 0


def test_a_lost_acknowledgement_is_uncertain_and_replaying_never_enqueues_again(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("lose_acknowledgement",)))

    lost = driver.run()
    replay = driver.run()
    reopened = driver.reopen()

    assert lost.state == replay.state == reopened.state == "uncertain"
    assert lost.receipts == ((0, None, "unknown"),)
    assert reopened.prompt_id is None
    assert driver.service.submissions == 1  # the server did take it
    assert driver.service.enqueue_calls == 1  # and nobody asked twice


def test_a_process_that_dies_after_the_acknowledgement_keeps_the_job_it_was_given(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(die_on_first_await=True))

    died = driver.run()
    reopened = driver.reopen()

    assert died.state == "interrupted"
    assert reopened.state == "uncertain"  # the job's end is unknown until it is asked for (#192)
    assert reopened.prompt_id == driver.service.accepted[0].prompt_id
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1


def test_an_explicit_rejection_is_a_failed_attempt_and_not_uncertain(tmp_path: Path) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("reject",)))

    rejected = driver.run()
    reopened = driver.reopen()

    assert rejected.state == reopened.state == "failed"
    assert rejected.receipts == ((0, None, "rejected"),)
    assert reopened.failure is not None and "refused" in reopened.failure
    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 0


def test_the_same_request_replays_the_recorded_attempt_without_a_second_enqueue(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    first = driver.run()

    replay = driver.run()

    assert first.state == replay.state == "completed"
    assert replay.prompt_id == first.prompt_id
    assert driver.service.enqueue_calls == 1


def test_another_request_under_a_used_operation_is_refused(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    driver.run()

    other = driver.run(request={"edits": [{"node_id": "20", "key": "strength", "value": 0.9}]})

    assert other.state == "refused" and other.objections
    assert driver.service.enqueue_calls == 1


# Durable evidence is finished before any assessment and reopens without the checkout


def test_the_evidence_reopens_with_no_checkout_server_or_evaluator(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    ran = driver.run()
    job = driver.service.accepted[0]
    rendered = driver.service.rendered(job.prompt_id)
    driver.assert_no_checkout()

    seen = driver.reopen()

    assert seen.state == "completed"
    assert (seen.operation_id, seen.iteration_id, seen.attempt_id) == (
        ran.operation_id, ran.iteration_id, ran.attempt_id,
    )  # fmt: skip
    assert seen.prompt_id == job.prompt_id == ran.prompt_id
    assert seen.receipts == ((0, job.prompt_id, "accepted"),)
    assert seen.graph_sha256 == graph_sha256(job.graph)
    (slot,) = seen.slots
    assert (slot.node_id, slot.replica, slot.status) == ("9", 0, "verified")
    assert (slot.width, slot.height, slot.sha256) == (8, 4, sha256(rendered))
    assert slot.file is not None and slot.path is not None
    assert not Path(slot.file).is_absolute() and ".." not in Path(slot.file).parts
    assert driver.store in slot.path.parents and slot.path.read_bytes() == rendered
    found = read(
        driver.target,
        operation_id=seen.operation_id or "",
        iteration_id=seen.iteration_id or "",
        attempt_id=seen.attempt_id or "",
    )
    [reference] = found.evidence.references
    assert (reference.slot, reference.sha256) == ("subject", sha256(REFERENCE_BYTES))
    assert found.evidence.replicas[0].graph_sha256 == graph_sha256(job.graph)


def advertised_by_engine(seen: Seen) -> dict[str, str | None]:
    """The digest the engine recorded for each retained file of the attempt, by project path."""
    assert seen.iteration is not None
    return {f.path: f.sha256 for f in seen.iteration.attempts[-1].files}


def leaf_of(digests: dict[str, str | None], project: Path) -> Path:
    status = next(path for path in digests if path.endswith("/status.json"))
    return project / status.rsplit("/", 1)[0]


def test_a_succeeded_execution_is_terminal_and_its_digests_hold_with_no_assessment(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)

    ran = driver.run()

    digests = advertised_by_engine(ran)
    status = json.loads((leaf_of(digests, driver.target) / "status.json").read_text())
    assert ran.state == "completed" and status["state"] == "complete"
    assert drifted(driver.target, digests) == {}
    assert driver.reopen().state == "completed"


def test_a_real_assessment_leaves_every_advertised_file_as_digested(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    digests = advertised_by_engine(driver.run())
    leaf = leaf_of(digests, driver.target)
    before = files(leaf)

    measured = assess(
        driver, "assess-a", criteria(("quality", 1)), RecordingCritic({"quality": 0.8})
    )

    assert measured.state == "measured"
    assert drifted(driver.target, digests) == {}
    assert {p: b for p, b in survivors(before).items() if b != before[p]} == {}
    assert set(files(leaf)) > set(before)  # the measurement is new files beside them


@pytest.mark.parametrize("damage", ["missing", "altered"])
def test_missing_or_altered_bytes_are_reported_and_never_replaced(
    tmp_path: Path, damage: str
) -> None:
    driver = Driver(tmp_path)
    driver.run()
    (slot,) = driver.reopen().slots
    assert slot.path is not None
    if damage == "missing":
        slot.path.unlink()
    else:
        slot.path.write_bytes(b"not what was rendered")

    (after,) = driver.reopen().slots

    assert after.status == damage
    assert after.sha256 == slot.sha256  # the recorded digest, not the file now there
    assert driver.service.enqueue_calls == 1


def test_a_saver_the_final_listing_lacks_keeps_the_other_image_and_settles_as_partial(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(withhold={"12"}), savers=2)

    ran = driver.run()
    seen = driver.reopen()

    assert ran.state == seen.state == "partial"  # the missing saver is explained, never success
    by_node = {s.node_id: s for s in seen.slots}
    assert {n: s.status for n, s in by_node.items()} == {"12": "gap", "9": "verified"}
    gap, kept = by_node["12"], by_node["9"]
    assert gap.file is None and gap.path is None and gap.sha256 is None
    assert kept.path is not None and kept.path.read_bytes()
    [named] = [o["failure"] for o in ran.outputs if o["failure"]]
    assert "12" in named  # the terminal report names the output the listing lacks


def test_a_runtime_error_is_a_known_failure_with_its_gap_and_the_next_attempt_is_new(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(runtime_error_at={0}))

    failed = driver.run()
    seen = driver.reopen()

    assert failed.state == seen.state == "failed"
    assert seen.failure is not None and "out of memory" in seen.failure
    assert [s.status for s in seen.slots] == ["gap"]  # no image, said so
    assert failed.prompt_id is not None and seen.prompt_id == failed.prompt_id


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
    (slot,) = damaged.reopen().slots
    assert slot.path is not None
    slot.path.unlink()

    seen = [d.reopen() for d in (failed, lost, damaged)]

    assert [s.state for s in seen] == ["failed", "uncertain", "completed"]
    assert seen[0].failure is not None and seen[0].prompt_id is not None
    assert seen[1].prompt_id is None and seen[1].receipts == ((0, None, "unknown"),)
    assert seen[2].failure is None and [s.status for s in seen[2].slots] == ["missing"]


def test_a_journal_copied_from_another_attempt_is_not_this_attempts_evidence(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    first = driver.run()
    one = driver.last
    driver.run("op-2")
    two = driver.last
    shutil.copy(
        driver.store / two.iteration_id / two.attempt_id / "execution.json",
        driver.store / one.iteration_id / one.attempt_id / "execution.json",
    )

    seen = driver.reopen(one)

    assert first.state == "completed"
    assert seen.state == "refused" and seen.objections
    assert seen.prompt_id is None


def test_a_file_that_belongs_to_another_attempt_is_not_this_attempts_evidence(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, savers=2)
    driver.run()
    one = driver.last
    driver.run("op-2")  # the same graph renders the same bytes under another attempt
    two = driver.last
    elsewhere = {s.node_id: s for s in driver.reopen(two).slots}
    record = driver.store / one.iteration_id / one.attempt_id / "execution.json"
    found = read(driver.target, **one.kwargs())
    hijacked = found.slots[0].node_id
    other = elsewhere[hijacked].file
    assert other is not None
    text = record.read_text("utf-8")
    ours = found.slots[0].path
    assert ours is not None
    prefix = ours.relative_to(driver.store / one.iteration_id / one.attempt_id).as_posix()
    target = "../../" + Path(other).relative_to("clo/output").as_posix()
    record.write_text(text.replace(prefix, target), "utf-8")

    seen = {s.node_id: s for s in driver.reopen(one).slots}

    assert seen[hijacked].status != "verified"
    assert seen[hijacked].path is None
    (kept,) = (s for n, s in seen.items() if n != hijacked)
    assert kept.status == "verified" and kept.path is not None


# An intentional rerun is new work that leaves earlier evidence readable


def test_an_unchanged_rerun_under_a_new_operation_has_distinct_evidence_and_the_old_stays(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    first = driver.run()
    one = driver.last
    earlier = (driver.store / one.iteration_id).rglob("*")
    before = {p: p.read_bytes() for p in earlier if p.is_file()}

    second = driver.run("op-2")
    two = driver.last

    assert (first.state, second.state) == ("completed", "completed")
    assert driver.service.submissions == 2
    assert first.prompt_id != second.prompt_id
    assert one.iteration_id != two.iteration_id
    (a,), (b,) = driver.reopen(one).slots, driver.reopen(two).slots
    assert a.sha256 == b.sha256  # identical bytes
    assert a.path != b.path  # retained at distinct full paths
    assert {p: p.read_bytes() for p in before} == before


def test_an_attempt_the_project_does_not_hold_is_refused(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    driver.run()

    seen = driver.reopen(Ids("op-9", "iter-9", "iter-9-attempt-001"))

    assert seen.state == "refused" and seen.objections
    with pytest.raises(RetainedError):
        read(driver.target, operation_id="op-9", iteration_id="iter-9", attempt_id="x-1")


def test_an_unknown_base_is_refused_by_the_engine_before_any_platform_call(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)

    with pytest.raises(DirectedError):
        review(driver.target, "no-such-revision", TINT_REQUEST, driver.load)

    assert driver.service.enqueue_calls == 0
