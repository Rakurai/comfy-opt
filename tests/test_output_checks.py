"""E13 and E17 at the evaluator: output checks per output and in aggregate.

A scripted critic answers each image with detections the test chooses, so every status below is
worked by hand from the element lists. Checks are evidence: the scores, the aggregates and the
run's state are those of a run with no checks (ADR-0006).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.run_record import AnalystSkipped, Failure
from comfy_opt.evaluator import StubCritic, evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.critics import Judged, Malformed, ScriptedCritic, Unavailable
from tests.support.evidence import DECODED, MISSING, UNDECODED, build_replicas, build_run
from tests.support.goals import axis

pytestmark = pytest.mark.usefixtures("isolated_git")

SCORES = {"adherence": 0.8, "realism": 0.4}
CHECKS = ["required.apple", "required.red_table", "forbidden.text", "forbidden.logo"]
PASSING = {
    "apple": "present",
    "red table": "present",
    "rug": "absent",
    "text": "absent",
    "logo": "absent",
}
OPTIMUS_CONSTRAINT_NAME = re.compile(r"^[\w.\-]+$")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 3), axis("realism", 1)],
        required_elements=["apple", "red table"],
        optional_elements=["rug"],
        forbidden_elements=["text", "logo"],
    )
    return target


def judged(**changes: str) -> Judged:
    """A reply that passes every check, except where `changes` (by element, `_` for a space)
    detects otherwise."""
    detections = dict(PASSING)
    detections.update({name.replace("_", " "): value for name, value in changes.items()})
    return Judged(SCORES, detections)


def dumped(result: Any) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(result.manifest.model_dump_json())
    return document


def outputs_of(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for r in document["replicas"] for o in r["outputs"]]


def statuses(output: dict[str, Any]) -> dict[str, str]:
    return {c["name"]: c["status"] for c in output["checks"]}


def reasons(output: dict[str, Any]) -> dict[str, str | None]:
    return {c["name"]: c["reason"] for c in output["checks"]}


def aggregate(document: dict[str, Any], name: str) -> tuple[str, int, int, int]:
    entry = document["checks"][name]
    return entry["status"], entry["passed"], entry["failed"], entry["unverified"]


# Per output


def test_each_required_and_forbidden_element_has_one_check_and_optional_elements_have_none(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root")

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged())))

    [output] = outputs_of(document)
    assert [c["name"] for c in output["checks"]] == CHECKS
    assert list(document["checks"]) == CHECKS
    assert output["detections"]["rug"] == "absent"
    assert set(statuses(output).values()) == {"passed"}


@pytest.mark.parametrize(
    ("detection", "status", "reason"),
    [
        ("present", "passed", None),
        ("absent", "failed", None),
        ("not_judged", "unverified", "not_judged"),
    ],
)
def test_a_required_element_is_checked_for_presence(
    target: Path, tmp_path: Path, detection: str, status: str, reason: str | None
) -> None:
    evidence, _ = build_run(tmp_path / "root")

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged(apple=detection))))

    [output] = outputs_of(document)
    assert statuses(output)["required.apple"] == status
    assert reasons(output)["required.apple"] == reason
    assert statuses(output)["required.red_table"] == "passed"


@pytest.mark.parametrize(
    ("detection", "status", "reason"),
    [
        ("absent", "passed", None),
        ("present", "failed", None),
        ("not_judged", "unverified", "not_judged"),
    ],
)
def test_a_forbidden_element_is_checked_for_absence(
    target: Path, tmp_path: Path, detection: str, status: str, reason: str | None
) -> None:
    evidence, _ = build_run(tmp_path / "root")

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged(logo=detection))))

    [output] = outputs_of(document)
    assert statuses(output)["forbidden.logo"] == status
    assert reasons(output)["forbidden.logo"] == reason
    assert statuses(output)["forbidden.text"] == "passed"


@pytest.mark.parametrize(
    ("element", "check"),
    [
        ("red apple", "required.red_apple"),
        ("a  b", "required.a_b"),
        ("a/b?c", "required.a_b_c"),
        ("a.b-c_d", "required.a.b-c_d"),
        ("café au lait", "required.café_au_lait"),
        ("!!x", "required._x"),
        ("x!", "required.x_"),
    ],
)
def test_an_element_name_is_normalized_into_an_optimus_constraint_name(
    tmp_path: Path, element: str, check: str
) -> None:
    target = fresh_target(tmp_path)
    write_goal(
        target, axes=[axis("adherence", 1), axis("realism", 1)], required_elements=[element]
    )
    evidence, _ = build_run(tmp_path / "root")

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged())))

    assert list(document["checks"]) == [check]
    assert [c["name"] for c in outputs_of(document)[0]["checks"]] == [check]
    assert OPTIMUS_CONSTRAINT_NAME.fullmatch(check)


def test_a_goal_without_required_or_forbidden_elements_has_no_checks(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 1), axis("realism", 1)], optional_elements=["rug"])
    evidence, _ = build_run(tmp_path / "root")

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged())))

    assert outputs_of(document)[0]["checks"] == []
    assert document["checks"] == {}
    assert outputs_of(document)[0]["detections"] == {"rug": "absent"}


# Outputs that were not scored


@pytest.mark.parametrize(
    ("reply", "reason"),
    [(Unavailable(), "analyst_unavailable"), (Malformed(), "analyst_malformed")],
    ids=["unavailable", "malformed"],
)
def test_an_output_the_analyst_failed_on_has_every_check_unverified_with_the_reason(
    target: Path, tmp_path: Path, reply: Unavailable | Malformed, reason: str
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(reply, judged())))

    failed, scored = outputs_of(document)
    assert failed["status"] == "evaluator_failed_with_image"
    assert statuses(failed) == dict.fromkeys(CHECKS, "unverified")
    assert reasons(failed) == dict.fromkeys(CHECKS, reason)
    assert set(statuses(scored).values()) == {"passed"}


@pytest.mark.parametrize(
    "skipped",
    [
        {"reason": "analyst_not_configured"},
        {"reason": "analyst_key_missing", "variable": "TEST_LOCAL_KEY"},
    ],
    ids=["not configured", "key missing"],
)
def test_with_no_analyst_every_check_is_unverified_as_not_configured(
    target: Path, tmp_path: Path, skipped: dict[str, Any]
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])

    document = dumped(evaluate_run(target, evidence, AnalystSkipped(**skipped)))

    for output in outputs_of(document):
        assert statuses(output) == dict.fromkeys(CHECKS, "unverified")
        assert reasons(output) == dict.fromkeys(CHECKS, "analyst_not_configured")
    for name in CHECKS:
        assert aggregate(document, name) == ("unverified", 0, 0, 2)


def test_the_stub_critic_judges_no_element_so_every_check_is_unverified_as_not_judged(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root")

    document = dumped(evaluate_run(target, evidence, StubCritic()))

    [output] = outputs_of(document)
    assert output["status"] == "scored"
    assert statuses(output) == dict.fromkeys(CHECKS, "unverified")
    assert reasons(output) == dict.fromkeys(CHECKS, "not_judged")


@pytest.mark.parametrize("how", [MISSING, UNDECODED])
def test_a_slot_with_no_decoded_image_has_every_check_not_judged_and_keeps_replica_failed(
    target: Path, tmp_path: Path, how: str
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", how)]])

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged())))

    _, lost = outputs_of(document)
    assert statuses(lost) == dict.fromkeys(CHECKS, "unverified")
    assert reasons(lost) == dict.fromkeys(CHECKS, "not_judged")
    assert "replica_failed" in {e["kind"] for e in lost["missing_evidence"]}


def test_a_decoded_output_of_a_failed_run_is_not_scored_and_has_every_check_not_judged(
    target: Path, tmp_path: Path
) -> None:
    failure = Failure(phase="submit", code="comfy_rejected", message="rejected")
    evidence, _ = build_run(tmp_path / "root", failure=failure)
    critic = ScriptedCritic(judged())

    document = dumped(evaluate_run(target, evidence, critic))

    [output] = outputs_of(document)
    assert output["status"] == "evaluator_failed_with_image"
    assert statuses(output) == dict.fromkeys(CHECKS, "unverified")
    assert reasons(output) == dict.fromkeys(CHECKS, "not_judged")
    assert critic.seen == []
    for name in CHECKS:
        assert aggregate(document, name) == ("unverified", 0, 0, 1)


# In aggregate


def test_a_check_fails_when_it_failed_on_any_output_and_counts_each_member_of_a_dedupe_group(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root", [[("9", DECODED, image)] for image in ("a", "a", "b", "b")]
    )

    document = dumped(
        evaluate_run(target, evidence, ScriptedCritic(judged(apple="absent"), judged()))
    )

    assert aggregate(document, "required.apple") == ("failed", 2, 2, 0)
    assert aggregate(document, "required.red_table") == ("passed", 4, 0, 0)


def test_failed_takes_precedence_over_unverified_and_unverified_over_passed(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root", [[("9", DECODED)] for _ in range(4)]
    )
    critic = ScriptedCritic(
        judged(),
        judged(apple="absent", logo="present"),
        Unavailable(),
        judged(apple="not_judged"),
    )

    document = dumped(evaluate_run(target, evidence, critic))

    assert aggregate(document, "required.apple") == ("failed", 1, 1, 2)
    assert aggregate(document, "forbidden.logo") == ("failed", 2, 1, 1)
    assert aggregate(document, "required.red_table") == ("unverified", 3, 0, 1)
    assert aggregate(document, "forbidden.text") == ("unverified", 3, 0, 1)
    assert [statuses(o)["required.apple"] for o in outputs_of(document)] == [
        "passed",
        "failed",
        "unverified",
        "unverified",
    ]


def test_a_check_that_passed_everywhere_passes_with_every_output_counted(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)] for _ in range(3)])

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(*[judged()] * 3)))

    for name in CHECKS:
        assert aggregate(document, name) == ("passed", 3, 0, 0)


def test_a_partial_batch_leaves_each_check_unverified_with_the_lost_slot_counted(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root", [[("9", DECODED)], [("9", MISSING)], [("9", DECODED)]]
    )

    document = dumped(evaluate_run(target, evidence, ScriptedCritic(judged(), judged())))

    for name in CHECKS:
        assert aggregate(document, name) == ("unverified", 2, 0, 1)
    assert document["state"] == "complete"


def test_a_failed_check_still_fails_the_aggregate_when_another_slot_was_lost(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root", [[("9", DECODED)], [("9", MISSING)], [("9", DECODED)]]
    )

    document = dumped(
        evaluate_run(target, evidence, ScriptedCritic(judged(text="present"), judged()))
    )

    assert aggregate(document, "forbidden.text") == ("failed", 1, 1, 1)


# Checks are evidence, not gates


def test_a_failed_check_changes_no_score_aggregate_status_or_state(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(tmp_path / "root")

    result = evaluate_run(
        target, evidence, ScriptedCritic(judged(apple="absent", text="present"))
    )

    document = dumped(result)
    assert aggregate(document, "required.apple")[0] == "failed"
    assert aggregate(document, "forbidden.text")[0] == "failed"
    assert [o["status"] for o in outputs_of(document)] == ["scored"]
    assert outputs_of(document)[0]["scores"] == SCORES
    assert result.aggregate_metrics == pytest.approx(
        {"adherence": 0.8, "realism": 0.4, "weighted_blend": 0.7, "weighted_blend_std": 0.0}
    )
    assert (document["state"], document["failure"]) == ("complete", None)
    assert run.read_status().state == "complete"
    assert not any(key.startswith("checks.") for key in document["aggregates"])


def test_checks_hold_names_statuses_reasons_and_counts_and_no_prose(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])
    critic = ScriptedCritic(judged(apple="not_judged"), Unavailable("THE-FAULT-TEXT"))

    document = dumped(evaluate_run(target, evidence, critic))

    for output in outputs_of(document):
        for check in output["checks"]:
            assert set(check) == {"name", "status", "reason"}
            assert check["status"] in {"passed", "failed", "unverified"}
    for entry in document["checks"].values():
        assert set(entry) == {"status", "passed", "failed", "unverified"}
        assert all(type(entry[key]) is int for key in ("passed", "failed", "unverified"))
    numeric = {key: value for key, value in document.items() if key != "prose"}
    assert "THE-FAULT-TEXT" not in json.dumps(numeric)
