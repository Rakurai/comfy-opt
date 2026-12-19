"""Measuring a retained image again and again without rendering it again.

The image is the one a scripted ComfyUI service rendered when the installed engine ran an authorized
change through the registered platform, which never scored it (`tests.support.execution`). Each
assessment is made from the retained leaf alone with a scripted analyst, so what the tests read is
what a person or a search can recover: the criteria, the analyst, the numbers or the gap, and the
bytes the analyst was actually shown. Expected digests are hashed from the bytes the scripted
service served, and "nothing changed" is read from the files themselves. The engine removes its
detached checkout when a run ends, so every assessment here is made after checkout cleanup.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
from clo.models.experiment import primary_problem

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.output_checks import check_name
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.evaluator import EVALUATOR_VERSION
from comfy_opt.retained import RetainedError
from tests.support.assessment import (
    PRIMARY,
    RecordingCritic,
    as_result,
    assess,
    criteria,
    files,
    observations,
    survivors,
)
from tests.support.critics import Judged, Malformed, Unavailable
from tests.support.execution import Driver, Ids, ScriptedComfy
from tests.support.png import png_bytes
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

QUALITY = criteria(("quality", 1))
WARMTH = criteria(("warmth", 2), ("subtlety", 1))
LOOKALIKE = png_bytes(8, 4, (1, 2, 3))
"""A real image of the same size, which is not what the service rendered."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rendered_once(driver: Driver, state: str = "completed") -> bytes:
    """Run the change once and return the bytes the service rendered for it."""
    ran = driver.run()
    assert ran.state == state and ran.prompt_id is not None
    return driver.service.rendered(ran.prompt_id)


# Two assessments of one retained image, each recoverable from the store alone


def test_one_retained_image_is_measured_twice_and_both_are_recovered_after_cleanup(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    head = git(driver.target, "rev-parse", "HEAD")
    rendered = rendered_once(driver)
    assert observations(driver) == {}
    before = files(driver.store)
    first_critic = RecordingCritic({"quality": 0.8})
    second_critic = RecordingCritic({"warmth": 0.25, "subtlety": 0.75}, model="scripted-model-2")

    first = assess(driver, "assess-a", QUALITY, first_critic)
    assert git(driver.target, "status", "--porcelain") == ""
    assert git(driver.target, "rev-parse", "HEAD") == head
    driver.assert_no_checkout()
    second = assess(driver, "assess-b", WARMTH, second_critic)

    assert set(files(driver.store)) > set(before)  # the observations are files, not memory
    assert survivors(before) == before
    recovered = observations(driver)
    assert recovered == {"assess-a": first, "assess-b": second}
    for seen, wanted in ((first, ("quality",)), (second, ("warmth", "subtlety"))):
        assert seen.state == "measured"
        assert seen.criteria == wanted
        assert (seen.operation_id, seen.iteration_id, seen.attempt_id) == (
            driver.last.operation_id, driver.last.iteration_id, driver.last.attempt_id,
        )
        assert seen.evaluator_version == EVALUATOR_VERSION
        assert seen.analyst == "scripted"
        assert seen.analyst_prompt_version == "scripted-1"
        (media,) = seen.media
        assert (media.node_id, media.sha256, media.gaps) == ("9", sha256(rendered), ())
    assert (first.analyst_model, second.analyst_model) == ("scripted-model", "scripted-model-2")
    assert first.media[0].scores == {"quality": 0.8}
    assert first.aggregates["quality"] == 0.8 and first.aggregates[PRIMARY] == pytest.approx(0.8)
    assert second.media[0].scores == {"warmth": 0.25, "subtlety": 0.75}
    assert second.aggregates["warmth"] == 0.25 and second.aggregates["subtlety"] == 0.75
    assert second.aggregates[PRIMARY] == pytest.approx((2 * 0.25 + 0.75) / 3)
    for critic, axes in ((first_critic, ["quality"]), (second_critic, ["warmth", "subtlety"])):
        assert [[i.name for i in view.axes] for _, view in critic.seen] == [axes]
        assert critic.bytes_seen == [rendered]


def test_assessing_neither_renders_nor_starts_another_iteration(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    records = sorted(driver.store.rglob("execution.json"))

    assess(driver, "assess-a", QUALITY, RecordingCritic({"quality": 0.8}))
    assess(driver, "assess-b", WARMTH, RecordingCritic({"warmth": 0.5, "subtlety": 0.5}))

    assert driver.service.enqueue_calls == 1 and driver.service.submissions == 1
    assert len(driver.service.uploads) == 1
    assert sorted(driver.store.rglob("execution.json")) == records
    reopened = driver.reopen()
    assert reopened.state == "completed"
    assert [s.status for s in reopened.slots] == ["verified"]


def test_a_slot_that_never_produced_an_image_is_a_gap_beside_a_scored_one(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(withhold={"12"}), savers=2)
    rendered = rendered_once(driver, "partial")  # the final listing names the saver it lacks
    driver.assert_no_checkout()
    critic = RecordingCritic({"quality": 0.6})

    seen = assess(driver, "assess-a", QUALITY, critic)

    by_node = {m.node_id: m for m in seen.media}
    assert set(by_node) == {"9", "12"}
    assert by_node["9"].sha256 == sha256(rendered)
    assert by_node["9"].scores == {"quality": 0.6} and by_node["9"].gaps == ()
    assert by_node["12"].sha256 is None and by_node["12"].scores is None
    assert by_node["12"].gaps
    assert seen.state == "measured"
    assert seen.aggregates[PRIMARY] == pytest.approx(0.6)
    assert critic.bytes_seen == [rendered]
    assert observations(driver) == {"assess-a": seen}


def test_a_settled_partial_with_a_rejected_replica_is_measured_on_request_only(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("accept", "reject")), seed=None, replicas=2)
    ran = driver.run()
    assert ran.state == "partial"
    rendered = driver.service.rendered(ran.prompt_id or "")
    assert driver.service.enqueue_calls == 2
    receipts = driver.reopen().receipts
    critic = RecordingCritic({"quality": 0.6})

    seen = assess(driver, "assess-a", QUALITY, critic)

    assert critic.bytes_seen == [rendered]  # the one verified image, shown once, on request
    assert seen.state == "measured" and seen.aggregates[PRIMARY] == pytest.approx(0.6)
    kept, rejected = seen.media
    assert kept.scores == {"quality": 0.6} and kept.gaps == ()
    assert rejected.sha256 is None and rejected.scores is None and rejected.gaps
    reopened = driver.reopen()
    assert reopened.state == "partial" and reopened.receipts == receipts
    assert driver.service.enqueue_calls == 2
    assert observations(driver) == {"assess-a": seen}


def test_a_stopped_batch_is_not_scored_even_with_one_image(tmp_path: Path) -> None:
    driver = Driver(tmp_path, ScriptedComfy(enqueue=("accept", "reject")), seed=None, replicas=4)
    ran = driver.run()
    assert ran.state != "partial"
    critic = RecordingCritic({"quality": 0.6})

    seen = assess(driver, "assess-a", QUALITY, critic)

    assert seen.state in ("gap", "refused") and seen.aggregates == {}
    assert critic.seen == []


# Retained evidence survives damage, an analyst that gives up, and an attempted overwrite


@pytest.mark.parametrize("damage", ["missing", "altered"])
def test_missing_or_altered_media_is_a_gap_and_no_other_bytes_are_ever_shown(
    tmp_path: Path, damage: str
) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    driver.assert_no_checkout()
    (slot,) = driver.reopen().slots
    assert slot.path is not None
    earlier = assess(driver, "assess-a", QUALITY, RecordingCritic({"quality": 0.8}))
    if damage == "missing":
        slot.path.unlink()
    else:
        assert slot.path.read_bytes() != LOOKALIKE
        slot.path.write_bytes(LOOKALIKE)  # an image that decodes, and is not the recorded one
    before = files(driver.store)
    critic = RecordingCritic({"quality": 0.1})

    seen = assess(driver, "assess-b", QUALITY, critic)

    assert seen.state == "gap" and seen.aggregates == {}
    (media,) = seen.media
    assert media.scores is None and media.gaps
    assert critic.seen == [] and critic.bytes_seen == []
    assert survivors(before) == before
    assert slot.path.exists() == (damage == "altered")  # nothing was put in its place
    reopened = driver.reopen()
    assert reopened.state == "completed"
    assert [s.status for s in reopened.slots] == [damage]
    assert [s.sha256 for s in reopened.slots] == [slot.sha256]
    assert observations(driver)["assess-a"] == earlier
    assert observations(driver)["assess-b"] == seen
    assert driver.service.enqueue_calls == 1


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        pytest.param(Unavailable(), "analyst_unavailable", id="unavailable"),
        pytest.param(Malformed(), "analyst_malformed", id="malformed"),
    ],
)
def test_an_analyst_that_gives_up_is_a_recorded_gap_and_the_execution_stays_readable(
    tmp_path: Path, reply: Unavailable | Malformed, kind: str
) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    driver.assert_no_checkout()
    earlier = assess(driver, "assess-a", QUALITY, RecordingCritic({"quality": 0.8}))
    before = files(driver.store)

    failed = assess(driver, "assess-b", WARMTH, RecordingCritic(reply))

    assert failed.state == "gap" and failed.aggregates == {}
    assert failed.criteria == ("warmth", "subtlety")
    assert failed.analyst == "scripted"
    (media,) = failed.media
    assert media.scores is None and kind in media.gaps
    assert survivors(before) == before
    reopened = driver.reopen()
    assert reopened.state == "completed"
    assert [s.status for s in reopened.slots] == ["verified"]
    assert observations(driver) == {"assess-a": earlier, "assess-b": failed}


def test_an_attempted_overwrite_is_refused_and_every_retained_byte_stays(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    driver.assert_no_checkout()
    first = assess(driver, "assess-a", QUALITY, RecordingCritic({"quality": 0.8}))
    before = files(driver.store)

    again = assess(driver, "assess-a", WARMTH, RecordingCritic({"warmth": 0.9, "subtlety": 0.9}))

    assert again.state == "refused" and again.objections and all(again.objections)
    assert files(driver.store) == before
    assert observations(driver) == {"assess-a": first}


def test_an_attempt_the_store_does_not_hold_is_refused_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    before = files(driver.store)
    critic = RecordingCritic({"quality": 0.8})

    seen = assess(driver, "assess-a", QUALITY, critic, Ids("op-9", "iter-9", "iter-9-attempt-001"))

    assert seen.state == "refused" and seen.objections
    assert critic.seen == []
    assert files(driver.store) == before


# The native numbers are what a search reads; optimus decides what they mean


@pytest.mark.parametrize(
    ("reply", "problems", "feasible", "primary"),
    [
        pytest.param(
            Judged({"quality": 0.0}, {"banding": "absent"}),
            (None,),
            True,
            0.0,
            id="zero_is_a_usable_primary",
        ),
        pytest.param(
            Judged({"quality": 0.9}, {"banding": "present"}),
            (None,),
            False,
            0.9,
            id="a_failed_constraint_leaves_the_measurement_and_ends_eligibility",
        ),
        pytest.param(
            Unavailable(),
            ("primary_missing",),
            False,
            None,
            id="a_gap_is_no_measurement",
        ),
        pytest.param(
            Judged({"quality": float("nan")}, {"banding": "absent"}),
            ("primary_missing", "primary_nonfinite"),
            None,
            None,
            id="an_unusable_primary_is_no_measurement",
        ),
    ],
)
def test_the_retained_numbers_reach_optimus_as_they_were_measured(
    tmp_path: Path,
    reply: Judged | Unavailable,
    problems: tuple[str | None, ...],
    feasible: bool | None,
    primary: float | None,
) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    driver.assert_no_checkout()
    goal = criteria(("quality", 1), forbidden=("banding",))
    measured = assess(driver, "assess-a", goal, RecordingCritic(reply))

    recovered = observations(driver)["assess-a"]

    for seen in (measured, recovered):
        assert set(seen.constraints) == {check_name("forbidden", "banding")}
        result = as_result(seen)
        assert primary_problem(result, PRIMARY) in problems
        if feasible is not None:
            assert result.feasible is feasible
        if primary is None:
            assert PRIMARY not in result.aggregate_metrics
        else:
            assert result.aggregate_metrics[PRIMARY] == pytest.approx(primary)


# What was verified is what is scored, and a record read back must be the one that was made


def test_an_image_replaced_while_the_assessment_is_claimed_never_reaches_the_analyst(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    driver = Driver(tmp_path)
    rendered = rendered_once(driver)
    driver.assert_no_checkout()
    (slot,) = driver.reopen().slots
    assert slot.path is not None
    retained = slot.path
    claim = RunDirectory.claim

    def replacing(path: Path, execution: object = None) -> RunDirectory:
        run = claim(path, execution)  # type: ignore[arg-type]
        if "assessments" in path.parts:
            retained.write_bytes(LOOKALIKE)  # a decodable image of the same size
        return run

    monkeypatch.setattr(RunDirectory, "claim", replacing)
    critic = RecordingCritic({"quality": 0.8})

    seen = assess(driver, "assess-a", QUALITY, critic)

    assert retained.read_bytes() == LOOKALIKE  # the replacement did happen
    assert LOOKALIKE not in critic.bytes_seen
    assert all(shown == rendered for shown in critic.bytes_seen)
    (media,) = seen.media
    assert (media.scores is not None) == bool(critic.bytes_seen)
    assert media.scores is not None or media.gaps


def assessment_directory(driver: Driver, assessment_id: str) -> Path:
    (found,) = driver.store.rglob(f"assessments/{assessment_id}")
    return found


def test_a_copied_assessment_directory_is_not_read_as_another_assessment(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    driver.assert_no_checkout()
    first = assess(driver, "assess-a", QUALITY, RecordingCritic({"quality": 0.8}))
    home = assessment_directory(driver, "assess-a")
    assert observations(driver) == {"assess-a": first}

    shutil.copytree(home, home.parent / "assess-copy")

    with pytest.raises((ComfyOptError, RetainedError)):
        observations(driver)


def test_a_retained_copy_of_the_image_that_no_longer_matches_its_record_is_not_read(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    rendered_once(driver)
    driver.assert_no_checkout()
    assess(driver, "assess-a", QUALITY, RecordingCritic({"quality": 0.8}))
    images = [
        path
        for path in assessment_directory(driver, "assess-a").rglob("*")
        if path.is_file() and path.read_bytes().startswith(b"\x89PNG")
    ]
    assert images, "the assessment keeps the image its analyst was shown"
    for image in images:
        image.write_bytes(LOOKALIKE)

    with pytest.raises((ComfyOptError, RetainedError)):
        observations(driver)
