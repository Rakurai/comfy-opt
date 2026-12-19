"""Explicit recovery and settlement of an attempt whose process ended, on the installed engine.

The engine is Optimus's own `review`, `run` and `recover`; the platform is `ComfyOptPlatformAdapter`
on the scripted ComfyUI service of `tests.support.execution`, which counts every enqueue, wait,
output query and fetch itself. Optimus owns the attempt's identity, the one retained iteration and
the refusal of a lookup it cannot trust. These cases read what the platform adds: the images and
realized seeds it kept before the process ended, the job it looks up and never submits again, and
the bytes it never replaces. Reading evidence (`Driver.reopen`) never asks the service anything.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from clo.cli.app import app as clo_app
from clo.core.directed import discover
from typer.testing import CliRunner

import comfy_opt.adapter
from comfy_opt.comfy_client import OutputRef
from tests.support.execution import Driver, Ids, Interrupted, ScriptedComfy, Seen
from tests.support.fakes import Connector
from tests.support.png import png_bytes

pytestmark = pytest.mark.usefixtures("isolated_git")


def snapshot(driver: Driver) -> dict[Path, bytes]:
    """Every file the engine's leaves hold now."""
    return {p: p.read_bytes() for p in driver.store.rglob("*") if p.is_file()}


def jobs(driver: Driver) -> tuple[str, ...]:
    return tuple(job.prompt_id for job in driver.service.accepted)


def verified(driver: Driver) -> list[tuple[Path | None, str | None]]:
    return [(s.path, s.sha256) for s in driver.reopen().slots if s.status == "verified"]


# The platform keeps what a finished replica produced when the process dies waiting for the next


def interrupted_second_job(tmp_path: Path, **service: object) -> Driver:
    """Two drawn replicas: the first finished and was fetched, the process died waiting on the
    second, whose acknowledgement was already durable."""
    scripted = ScriptedComfy(await_dies_at={1}, **service)  # type: ignore[arg-type]
    driver = Driver(tmp_path, scripted, seed=None, replicas=2)
    assert driver.run().state == "interrupted"
    return driver


def test_a_replica_that_finished_before_the_process_died_keeps_its_image_and_seeds(
    tmp_path: Path,
) -> None:
    driver = interrupted_second_job(tmp_path)
    first, second = driver.service.accepted
    (png,) = driver.store.rglob("*.png")  # the first replica's image is on disk
    asked = list(driver.service.queries)

    held = driver.reopen()

    assert held.state == "uncertain"
    assert held.receipts == (
        (0, first.prompt_id, "accepted"),
        (1, second.prompt_id, "accepted"),
    )
    assert [(s.replica, s.status) for s in held.slots] == [(0, "verified"), (1, "gap")]
    assert held.slots[0].path == png
    assert png.read_bytes() == driver.service.rendered(first.prompt_id)
    assert held.seeds == tuple({"3.seed": j.graph["3"]["inputs"]["seed"]} for j in (first, second))
    assert driver.service.queries == asked  # reading looked nothing up
    assert driver.service.enqueue_calls == 2


def test_recovery_after_a_finished_replica_adds_the_acknowledged_job_and_keeps_the_first(
    tmp_path: Path,
) -> None:
    driver = interrupted_second_job(tmp_path, distinct_fetches=True)
    first, second = driver.service.accepted
    (png,) = driver.store.rglob("*.png")
    kept = png.read_bytes()

    recovered = driver.recover()
    seen = driver.reopen()

    assert recovered.state == seen.state == "completed"
    assert recovered.receipts == (
        (0, first.prompt_id, "accepted"),
        (1, second.prompt_id, "accepted"),
    )
    assert [(s.replica, s.status) for s in seen.slots] == [(0, "verified"), (1, "verified")]
    assert seen.slots[0].path == png and png.read_bytes() == kept  # never fetched again
    assert driver.service.fetches == 2
    assert driver.service.enqueue_calls == 2  # recovery submitted nothing


# An image retained before a fetch failed stays the evidence; recovery fills only the gap


@pytest.mark.parametrize("lost_again", [0, 1], ids=["one_lost_fetch", "recovery_loses_one_too"])
def test_recovery_keeps_the_image_retained_before_a_fetch_failed_and_fills_only_the_gap(
    tmp_path: Path, lost_again: int
) -> None:
    lost = {2, *range(3, 3 + lost_again)}
    service = ScriptedComfy(lose_fetch_at=lost, distinct_fetches=True)
    driver = Driver(tmp_path, service, savers=2)
    assert driver.run().state == "uncertain"
    [(path, sha256)] = verified(driver)
    assert path is not None
    original = path.read_bytes()
    asked = list(service.queries)
    assert driver.reopen().state == "uncertain" and service.queries == asked

    for _ in range(lost_again):
        assert driver.recover().state == "uncertain"
        assert verified(driver) == [(path, sha256)] and path.read_bytes() == original
    recovered = driver.recover()

    seen = driver.reopen()
    assert recovered.state == seen.state == "completed"
    assert [s.status for s in seen.slots] == ["verified", "verified"]
    assert (path, sha256) in verified(driver) and path.read_bytes() == original
    assert service.enqueue_calls == 1 and service.submissions == 1


def test_a_listing_with_fewer_images_keeps_every_known_slot_and_proves_nothing(
    tmp_path: Path,
) -> None:
    service = ScriptedComfy(listings=(3, 1), lose_fetch_at={3}, distinct_fetches=True)
    driver = Driver(tmp_path, service)
    driver.run()
    held = driver.reopen()
    assert [s.status for s in held.slots] == ["verified", "verified", "gap"]
    known = [(s.path, s.sha256) for s in held.slots[:2]]

    again = driver.recover()  # the server now lists one image of the three it listed before

    seen = driver.reopen()
    assert again.state == seen.state == "uncertain"
    assert [s.status for s in seen.slots] == ["verified", "verified", "gap"]
    assert [(s.path, s.sha256) for s in seen.slots[:2]] == known
    assert service.enqueue_calls == 1


def test_an_image_changed_before_recovery_is_left_untouched_and_never_shown_as_verified(
    tmp_path: Path,
) -> None:
    driver = interrupted_second_job(tmp_path, distinct_fetches=True)
    (png,) = driver.store.rglob("*.png")
    changed = png_bytes(8, 4, (200, 0, 0))
    png.write_bytes(changed)  # someone replaced the retained image after it was recorded

    recovered = driver.recover()

    seen = driver.reopen()
    assert recovered.state != "completed" and seen.state != "completed"
    assert png.read_bytes() == changed  # recovery did not put its own bytes over it
    assert png not in {p for p, _ in verified(driver)}
    assert seen.slots[0].status != "verified"
    assert driver.service.enqueue_calls == 2


# Recovery that overlaps or is itself interrupted leaves one whole, settled record


def images(driver: Driver) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in driver.store.rglob("*.png")}


def test_two_overlapping_recoveries_settle_one_attempt_and_never_overwrite_its_bytes(
    tmp_path: Path,
) -> None:
    service = ScriptedComfy(die_on_first_await=True, distinct_fetches=True)
    driver = Driver(tmp_path, service)
    driver.run()
    ids = driver.last
    during: list[tuple[Seen, dict[Path, bytes]]] = []

    def another_process_recovers() -> None:
        done = driver.recover(ids)
        during.append((done, images(driver)))

    service.on_fetch = another_process_recovers

    recovered = driver.recover(ids)

    seen = driver.reopen(ids)
    assert recovered.state == seen.state == "completed"
    [(overlapping, then)] = during
    assert overlapping.state in {"completed", "uncertain", "refused"}  # one may wait or decline
    assert [s.status for s in seen.slots] == ["verified"]
    assert len(images(driver)) == 1
    if overlapping.state == "completed":  # what it settled stands: the later fetch replaced nothing
        assert images(driver) == then
    [settled] = discover(driver.target)
    assert settled.outcome == "succeeded"
    assert service.enqueue_calls == 1


def test_a_recovery_the_process_dies_in_does_not_hold_the_attempt_against_the_next(
    tmp_path: Path,
) -> None:
    service = ScriptedComfy(die_on_first_await=True, distinct_fetches=True)
    driver = Driver(tmp_path, service)
    driver.run()
    ids = driver.last

    def die() -> None:
        raise Interrupted

    service.on_fetch = die
    with pytest.raises(Interrupted):
        driver.recover(ids)
    later = driver.recover(ids)

    seen = driver.reopen(ids)
    assert later.state == seen.state == "completed"
    assert [s.status for s in seen.slots] == ["verified"]
    assert service.enqueue_calls == 1


# A job the platform cannot establish is refused and the attempt stays as recorded


def forget_the_job(driver: Driver, _attempt: Ids) -> None:
    driver.service.forget_jobs()


def lose_the_journal(driver: Driver, attempt: Ids) -> None:
    (driver.store / attempt.iteration_id / attempt.attempt_id / "execution.json").unlink()


def swap_in_another_attempts_journal(driver: Driver, attempt: Ids) -> None:
    driver.run("op-2")
    other = driver.last
    leaf = driver.store / attempt.iteration_id / attempt.attempt_id
    (leaf / "execution.json").write_bytes(
        (driver.store / other.iteration_id / other.attempt_id / "execution.json").read_bytes()
    )


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(forget_the_job, id="job_lost_by_the_server"),
        pytest.param(lose_the_journal, id="journal_missing"),
        pytest.param(swap_in_another_attempts_journal, id="journal_of_another_attempt"),
    ],
)
def test_recovery_that_cannot_establish_the_job_is_refused_and_changes_nothing(
    tmp_path: Path, damage: Callable[[Driver, Ids], None]
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(die_on_first_await=True))
    driver.run()
    attempt = driver.last
    (job,) = jobs(driver)
    damage(driver, attempt)
    recorded, enqueued = discover(driver.target), driver.service.enqueue_calls
    files, asked = snapshot(driver), len(driver.service.queries)

    refused = driver.recover(attempt)

    assert refused.state == "refused"
    assert refused.objections[0].startswith("RECOVERY_REFUSED")
    assert discover(driver.target) == recorded
    assert snapshot(driver) == files
    assert driver.service.enqueue_calls == enqueued
    assert {j for _, j in driver.service.queries[asked:]} <= {job}  # no other job was asked about


# The installed command resolves the job the attempt was given, with no checkout


def test_the_recover_command_resolves_the_acknowledged_job_under_the_same_identities(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = ScriptedComfy(die_on_first_await=True)
    driver = Driver(tmp_path, service)
    driver.run()
    ids = driver.last
    (job,) = jobs(driver)
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", Connector(service))

    result = CliRunner().invoke(
        clo_app,
        ["direct", "recover", "--iteration", ids.iteration_id]
        + ["-d", str(driver.target), "-o", "json"],
    )

    assert result.exit_code == 0, result.output
    done = json.loads(result.stdout)
    [attempt] = done["attempts"]
    assert (done["operation_id"], done["iteration_id"]) == (ids.operation_id, ids.iteration_id)
    assert attempt["attempt_id"] == ids.attempt_id and done["outcome"] == "succeeded"
    assert attempt["submissions"] == [{"replica": 0, "reference": job, "state": "accepted"}]
    assert {f["status"] for f in attempt["files"]} == {"verified"}
    assert service.enqueue_calls == 1
    driver.assert_no_checkout()


# A batch that ends with some members failed settles as a partial batch, never as success


def mixed_batch(tmp_path: Path) -> Driver:
    """Two drawn replicas: the first job ended in a node error, and the process died waiting on
    the second job, which the server had acknowledged."""
    service = ScriptedComfy(runtime_error_at={0}, await_dies_at={1})
    driver = Driver(tmp_path, service, seed=None, replicas=2)
    assert driver.run().state == "interrupted"
    return driver


def test_a_known_failure_beside_an_interrupted_job_is_uncertain_until_recovery_settles_it(
    tmp_path: Path,
) -> None:
    driver = mixed_batch(tmp_path)
    first, second = driver.service.accepted
    receipts = ((0, first.prompt_id, "accepted"), (1, second.prompt_id, "accepted"))
    [pending] = discover(driver.target)
    assert pending.outcome == "uncertain"  # not assessable while a job's end is unknown
    assert driver.reopen().receipts == receipts

    done = driver.recover()

    assert done.state == "partial"
    assert done.receipts == receipts
    assert driver.service.enqueue_calls == 2 and len(done.seeds) == 2  # nothing more submitted
    slots = {s.replica: s for s in driver.reopen().slots}
    assert (slots[0].status, slots[1].status) == ("gap", "verified")
    failures = {o["replica"]: o["failure"] for o in done.outputs}
    assert isinstance(failures[0], str) and failures[0].strip() and failures[1] is None
    held = driver.reopen()  # the actionable detail is the retained evidence's, not the summary's
    assert any("out of memory" in m for m in (held.failure, *held.failures) if m)


def test_a_batch_with_any_job_still_unknown_stays_uncertain(tmp_path: Path) -> None:
    driver = mixed_batch(tmp_path)
    _, second = driver.service.accepted
    driver.service.forget_job(second.prompt_id)
    recorded = discover(driver.target)

    refused = driver.recover()

    assert refused.state == "refused" and refused.objections[0].startswith("RECOVERY_REFUSED")
    assert discover(driver.target) == recorded and recorded[0].outcome == "uncertain"
    assert driver.service.enqueue_calls == 2


def test_two_replicas_submitted_with_the_second_rejected_settle_as_a_partial_batch(
    tmp_path: Path,
) -> None:
    service = ScriptedComfy(enqueue=("accept", "reject"))
    driver = Driver(tmp_path, service, seed=None, replicas=2)

    ran = driver.run()

    (job,) = driver.service.accepted
    assert ran.state == "partial"  # every replica has a receipt; one image, one explained gap
    assert ran.receipts == ((0, job.prompt_id, "accepted"), (1, None, "rejected"))
    slots = {s.replica: s for s in driver.reopen().slots}
    assert (slots[0].status, slots[1].status) == ("verified", "gap")
    failures = {o["replica"]: o["failure"] for o in ran.outputs}
    assert failures[0] is None and failures[1]
    assert service.enqueue_calls == 2 and service.submissions == 1


# What the platform kept before the process died, whatever step it died in


class DiesInSecondFetch(ScriptedComfy):
    """The process ends as the second image of the job is being fetched."""

    dies = True

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        if self.fetches == 1 and self.dies:
            self.dies = False
            raise Interrupted
        return super().fetch_output(ref, dest_dir)


def test_an_image_kept_before_the_process_died_fetching_the_next_is_the_evidence_recovery_keeps(
    tmp_path: Path,
) -> None:
    service = DiesInSecondFetch(distinct_fetches=True)
    driver = Driver(tmp_path, service, savers=2)
    assert driver.run().state == "interrupted"
    [(path, sha256)] = verified(driver)
    assert path is not None
    kept = path.read_bytes()
    asked = list(service.queries)
    held = driver.reopen()
    assert held.state == "uncertain" and [s.status for s in held.slots].count("gap") == 1
    assert service.queries == asked

    recovered = driver.recover()

    seen = driver.reopen()
    assert recovered.state == seen.state == "completed"
    assert [s.status for s in seen.slots] == ["verified", "verified"]
    assert (path, sha256) in verified(driver) and path.read_bytes() == kept
    assert service.enqueue_calls == 1 and service.submissions == 1


def test_an_acknowledgement_that_never_arrived_stays_uncertain_and_asks_the_server_nothing(
    tmp_path: Path,
) -> None:
    service = ScriptedComfy(enqueue=("lose_acknowledgement",))
    driver = Driver(tmp_path, service)
    assert driver.run().state == "uncertain"
    before, files = list(service.queries), snapshot(driver)

    recovered = driver.recover()

    assert recovered.state == "uncertain"
    assert recovered.receipts == ((0, None, "unknown"),)
    assert service.queries == before  # a job that was never acknowledged is not looked up
    assert service.enqueue_calls == 1 and service.submissions == 1  # and never sent again
    assert snapshot(driver) == files


def test_a_fresh_authorized_attempt_after_a_recovery_keeps_its_own_identity_and_leaf(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(die_on_first_await=True))
    driver.run()
    first = driver.last
    assert driver.recover(first).state == "completed"
    settled = snapshot(driver)

    second = driver.run("op-2")

    assert second.state == "completed"
    assert (second.iteration_id, second.attempt_id) != (first.iteration_id, first.attempt_id)
    assert driver.service.enqueue_calls == 2  # the second operation was its own submission
    assert {p: b for p, b in snapshot(driver).items() if p in settled} == settled
