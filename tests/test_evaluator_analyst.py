"""E8 to E11, E14 (partial), E16 and the degraded-evaluation decision, at the evaluator.

A scripted critic stands in for the analyst, so these tests pin what the evaluator does with a
critique, a failed critique, and no analyst at all. Expected numbers are worked by hand from the
goal's weights (3 and 1 normalize to 0.75 and 0.25).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.run_record import (
    MissingEvidence,
)
from comfy_opt.evaluator import evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.critics import Malformed, ScriptedCritic, Unavailable
from tests.support.evidence import DECODED, build_replicas
from tests.support.goals import axis

pytestmark = pytest.mark.usefixtures("isolated_git")

NO_MISSING = {
    "replica_failed": 0,
    "goal_missing": 0,
    "analyst_not_configured": 0,
    "analyst_key_missing": 0,
    "analyst_unavailable": 0,
    "analyst_malformed": 0,
    "not_judged": 0,
}


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 3), axis("realism", 1)],
        required_elements=[{"name": "apple", "description": "A red apple"}],
        optional_elements=["table"],
        forbidden_elements=["text"],
    )
    return target


def outputs(result: Any) -> list[Any]:
    return [o for r in result.manifest.replicas for o in r.outputs]


def numeric_part(result: Any) -> str:
    document = json.loads(result.manifest.model_dump_json())
    return json.dumps({k: v for k, v in document.items() if k != "prose"})


# A configured analyst


def test_a_not_judged_element_adds_missing_evidence_targeting_it_on_each_group_member(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root", [[("9", DECODED, "same")], [("9", DECODED, "same")]]
    )
    critic = ScriptedCritic({"adherence": 0.5, "realism": 0.5}, detections={"table": "not_judged"})

    result = evaluate_run(target, evidence, critic)

    for output in outputs(result):
        assert output.status == "scored"
        assert output.detections["table"] == "not_judged"
        assert output.missing_evidence == (MissingEvidence(kind="not_judged", target="table"),)
    assert result.manifest.missing_evidence == {**NO_MISSING, "not_judged": 2}


@pytest.mark.parametrize(
    ("reply", "kind"),
    [(Unavailable(), "analyst_unavailable"), (Malformed(), "analyst_malformed")],
    ids=["unavailable", "malformed"],
)
def test_a_failed_group_is_unscored_with_its_kind_and_the_others_are_still_judged(
    target: Path, tmp_path: Path, reply: Unavailable | Malformed, kind: str
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root",
        [[("9", DECODED, "first")], [("9", DECODED, "first")], [("9", DECODED, "second")]],
    )
    critic = ScriptedCritic(reply, {"adherence": 0.4, "realism": 0.8})

    result = evaluate_run(target, evidence, critic)

    failed, twin, judged = outputs(result)
    for output in (failed, twin):
        assert output.status == "evaluator_failed_with_image"
        assert (output.scores, output.detections) == (None, None)
        assert output.metrics is not None
        assert output.missing_evidence == (MissingEvidence(kind=kind),)
    assert judged.status == "scored"
    assert result.manifest.state == "complete"
    assert result.manifest.missing_evidence == {**NO_MISSING, kind: 2}
    assert result.aggregate_metrics["weighted_blend"] == pytest.approx(0.5)
    assert reply.message in json.dumps(result.manifest.prose["analysis"])
    assert reply.message not in numeric_part(result)


# No analyst configured


# The result mapping and the stub critic
