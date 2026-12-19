"""E13 and E17 at the evaluator: output checks per output and in aggregate.

A scripted critic answers each image with detections the test chooses, so every status below is
worked by hand from the element lists. Checks are evidence: the scores, the aggregates and the
run's state are those of a run with no checks (ADR-0006).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.output_checks import check_name
from comfy_opt.core.run_record import Failure
from comfy_opt.evaluator import evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.critics import Judged, Malformed, ScriptedCritic, Unavailable
from tests.support.evidence import DECODED, build_replicas, build_run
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
    [("red apple", "required.red_apple"), ("a?b", "required.a_b")],
    ids=["space", "symbol"],
)
def test_an_element_name_is_normalized_into_an_optimus_constraint_name(
    element: str, check: str
) -> None:
    assert check_name("required", element) == check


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
