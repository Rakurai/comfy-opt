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

import comfy_opt.evaluator
from comfy_opt.core.run_record import (  # type: ignore[attr-defined, unused-ignore]
    EVALUATOR_FAILED,
    AnalystSkipped,
    MissingEvidence,
)
from comfy_opt.evaluator import StubCritic  # type: ignore[attr-defined, unused-ignore]
from tests.support.checks import SECRET, fresh_target, write_goal, write_sidecar
from tests.support.critics import CRITIC_TEXTS, Malformed, ScriptedCritic, Unavailable
from tests.support.evidence import DECODED, MISSING, build_replicas, build_run
from tests.support.goals import axis

pytestmark = pytest.mark.usefixtures("isolated_git")

# Typed loosely until the analyst seam replaces the scorer protocol; import it directly then.
evaluate_run: Any = comfy_opt.evaluator.evaluate_run

ELEMENTS = ("apple", "table", "text")
NO_MISSING = {
    "replica_failed": 0,
    "analyst_not_configured": 0,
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


def test_each_scored_output_has_every_axis_score_and_every_element_detection(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root")
    critic = ScriptedCritic(
        {"adherence": 0.8, "realism": 0.4}, detections={"table": "absent", "text": "absent"}
    )

    result = evaluate_run(target, evidence, critic)

    [output] = outputs(result)
    assert output.status == "scored"
    assert output.scores == {"adherence": 0.8, "realism": 0.4}
    assert output.detections == {"apple": "present", "table": "absent", "text": "absent"}
    assert output.missing_evidence == ()
    assert result.aggregate_metrics == pytest.approx(
        {"adherence": 0.8, "realism": 0.4, "weighted_blend": 0.7, "weighted_blend_std": 0.0}
    )
    assert result.manifest.state == "complete"
    assert result.manifest.analyst_skipped is None
    evaluator = result.manifest.evaluator
    assert (evaluator.version, evaluator.kind) == ("pipeline-1", "pipeline")
    assert evaluator.components is not None
    assert (
        evaluator.components.analyst,
        evaluator.components.analyst_model,
        evaluator.components.analyst_prompt_version,
    ) == ("scripted", "scripted-model", "scripted-1")


def test_the_critic_is_shown_the_trusted_descriptions(target: Path, tmp_path: Path) -> None:
    write_sidecar(target, axis_descriptions={"adherence": SECRET})
    evidence, run = build_run(tmp_path / "root")
    critic = ScriptedCritic({"adherence": 0.5, "realism": 0.5})

    evaluate_run(target, evidence, critic)

    [(image, view)] = critic.seen
    assert image == run.path / "outputs/replica-0/9-0/out.png"
    assert [(i.name, i.description) for i in view.axes] == [
        ("adherence", SECRET),
        ("realism", "What realism means"),
    ]
    assert [i.name for i in view.elements] == list(ELEMENTS)


def test_two_identical_replicas_of_four_cost_three_calls_and_all_four_carry_scores(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(
        tmp_path / "root",
        [[("9", DECODED, "same")], [("9", DECODED, "same")], [("9", DECODED)], [("9", DECODED)]],
    )
    critic = ScriptedCritic(
        {"adherence": 1.0, "realism": 1.0},
        {"adherence": 0.0, "realism": 0.0},
        {"adherence": 0.5, "realism": 0.5},
    )

    result = evaluate_run(target, evidence, critic)

    assert len(critic.seen) == 3
    assert [o.status for o in outputs(result)] == ["scored"] * 4
    assert [o.scores["adherence"] for o in outputs(result)] == [1.0, 1.0, 0.0, 0.5]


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


def test_a_configured_analyst_that_fails_every_group_fails_the_run(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])

    result = evaluate_run(target, evidence, ScriptedCritic(Unavailable(), Malformed()))

    assert result.manifest.state == "failed"
    assert result.manifest.failure is not None
    assert result.manifest.failure.code == EVALUATOR_FAILED
    assert result.aggregate_metrics == {}
    assert run.read_status().state == "failed"


def test_the_full_response_goes_to_the_analysis_file_and_nowhere_else(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_replicas(
        tmp_path / "root", [[("9", DECODED, "a")], [("9", DECODED, "b")]]
    )
    critic = ScriptedCritic({"adherence": 0.5, "realism": 0.5}, {"adherence": 0.6, "realism": 0.6})

    result = evaluate_run(target, evidence, critic)

    assert sorted(p.name for p in (run.path / "analysis").iterdir()) == ["0.json", "1.json"]
    first = json.loads((run.path / "analysis" / "0.json").read_text())
    assert first["axes"]["adherence"]["score"] == 0.5
    for text in CRITIC_TEXTS:
        assert text in json.dumps(first)
        assert text not in result.manifest.model_dump_json()
        assert text not in json.dumps([result.aggregate_metrics, result.details])


# No analyst configured


@pytest.mark.parametrize(
    ("skipped", "variable"),
    [
        ({"reason": "analyst_not_configured"}, None),
        ({"reason": "analyst_key_missing", "variable": "TEST_LOCAL_KEY"}, "TEST_LOCAL_KEY"),
    ],
    ids=["not configured", "key missing"],
)
def test_with_no_analyst_outputs_are_measured_unjudged_and_the_run_is_complete(
    target: Path, tmp_path: Path, skipped: dict[str, Any], variable: str | None
) -> None:
    evidence, run = build_replicas(
        tmp_path / "root", [[("9", DECODED)], [("9", MISSING)], [("9", DECODED)]]
    )
    record = AnalystSkipped(**skipped)

    result = evaluate_run(target, evidence, record)

    first, missing, third = outputs(result)
    for output in (first, third):
        assert output.status == "evaluator_failed_with_image"
        assert output.metrics is not None
        assert (output.scores, output.detections) == (None, None)
        assert output.missing_evidence == (MissingEvidence(kind="analyst_not_configured"),)
    assert missing.missing_evidence == (MissingEvidence(kind="replica_failed"),)
    manifest = result.manifest
    assert (manifest.state, manifest.failure, manifest.aggregates) == ("complete", None, {})
    assert result.aggregate_metrics == {}
    assert manifest.analyst_skipped == record
    assert manifest.analyst_skipped.variable == variable
    assert manifest.missing_evidence == {
        **NO_MISSING,
        "replica_failed": 1,
        "analyst_not_configured": 2,
    }
    assert manifest.evaluator.kind == "pipeline"
    assert manifest.evaluator.components is not None
    assert (
        manifest.evaluator.components.analyst,
        manifest.evaluator.components.analyst_model,
        manifest.evaluator.components.analyst_prompt_version,
    ) == ("none", None, None)
    assert result.details["analyst_skipped"] == record.model_dump()
    assert "instability" not in result.details
    assert run.read_status().state == "complete"
    assert not (run.path / "analysis").exists()
    assert not (run.path / "trust_audit.jsonl").exists()


# The result mapping and the stub critic


def test_the_result_names_its_evidence_and_evaluator_version(target: Path, tmp_path: Path) -> None:
    root = tmp_path / "root"
    evidence, run = build_run(root)
    critic = ScriptedCritic({"adherence": 0.5, "realism": 0.5})

    standalone = evaluate_run(target, evidence, critic, output_root=root)

    assert standalone.evidence_ref == "evaluations/r1"
    assert standalone.evaluator_version == "pipeline-1"


def test_a_run_outside_the_output_root_is_referenced_by_its_absolute_path(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(tmp_path / "chain")
    critic = ScriptedCritic({"adherence": 0.5, "realism": 0.5})

    result = evaluate_run(target, evidence, critic, output_root=tmp_path / "output")

    assert result.evidence_ref == str(run.path)
    assert Path(result.evidence_ref).is_absolute()


def test_the_stub_critic_scores_zero_and_judges_no_element(target: Path, tmp_path: Path) -> None:
    evidence, _ = build_run(tmp_path / "root")

    result = evaluate_run(target, evidence, StubCritic())

    [output] = outputs(result)
    assert output.scores == {"adherence": 0.0, "realism": 0.0}
    assert output.detections == dict.fromkeys(ELEMENTS, "not_judged")
    assert result.manifest.evaluator.kind == "stub"
    assert result.manifest.evaluator.components is not None
    assert result.manifest.evaluator.components.analyst == "stub"
