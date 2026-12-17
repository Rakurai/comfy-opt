"""E6 and E12: dedupe groups, per-output blends and the instability summary.

The evaluator scores each unique image once and lets every member of its dedupe group carry the
score. Expected numbers are worked by hand from the goal's weights (3, 1, 1 normalize to 0.6,
0.2, 0.2) and a scripted scorer, with rows chosen so the median of output blends differs from
the blend of axis medians and a group counts once per member.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import pytest

from comfy_opt.core.run_files import MANIFEST_FILE
from comfy_opt.core.run_record import OutputResult, ResultsManifest
from comfy_opt.evaluator import evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.evidence import DECODED, MISSING, UNDECODED, build_replicas
from tests.support.goals import axis
from tests.support.scoring import ScriptedScorer, flat

pytestmark = pytest.mark.usefixtures("isolated_git")

ROW_A = {"adherence": 1.0, "realism": 0.0, "composition": 0.0}  # blend 0.6
ROW_B = {"adherence": 0.0, "realism": 1.0, "composition": 1.0}  # blend 0.4
ROW_ZERO = flat(0.0)


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 3), axis("realism", 1), axis("composition", 1)])
    return target


def one_per_replica(*identities: str) -> list[list[tuple[str, str, str]]]:
    """One decoded output per replica; replicas sharing an identity have identical bytes."""
    return [[("9", DECODED, identity)] for identity in identities]


def outputs_of(manifest: ResultsManifest) -> list[OutputResult]:
    return [o for r in manifest.replicas for o in r.outputs]


def groups(manifest: ResultsManifest) -> list[object]:
    """Each output's dedupe group as the manifest serializes it; `"absent"` when it has none."""
    return [o.model_dump().get("dedupe_group", "absent") for o in outputs_of(manifest)]


def test_identical_outputs_form_one_group_scored_once_and_all_members_carry_the_score(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica("x", "x", "y", "x"))
    scorer = ScriptedScorer(ROW_A, ROW_B)

    result = evaluate_run(target, evidence, scorer)

    outputs = outputs_of(result.manifest)
    assert groups(result.manifest) == [0, 0, 1, 0]
    assert [o.scores for o in outputs] == [ROW_A, ROW_A, ROW_B, ROW_A]
    assert [o.status for o in outputs] == ["scored"] * 4
    first_of_each_group = [
        evidence.replicas[0].outputs[0].file,
        evidence.replicas[2].outputs[0].file,
    ]
    assert [p.relative_to(Path(evidence.run_dir)).as_posix() for p in scorer.seen] == (
        first_of_each_group
    )


def test_an_output_with_no_decoded_image_belongs_to_no_group(
    target: Path, tmp_path: Path
) -> None:
    replicas = [[("9", DECODED)], [("9", UNDECODED)], [("9", MISSING)]]
    evidence, _ = build_replicas(tmp_path / "root", replicas)

    result = evaluate_run(target, evidence, ScriptedScorer(ROW_A))

    assert groups(result.manifest) == [0, None, None]


def test_the_run_blend_is_the_median_of_output_blends_counting_a_group_once_per_member(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica("x", "x", "y"))

    result = evaluate_run(target, evidence, ScriptedScorer(ROW_A, ROW_ZERO))

    blends = [0.6, 0.6, 0.0]
    assert result.aggregate_metrics == pytest.approx(
        {
            "adherence": 1.0,
            "realism": 0.0,
            "composition": 0.0,
            "weighted_blend": statistics.median(blends),
            "weighted_blend_std": statistics.pstdev(blends),
        }
    )
    assert result.aggregate_metrics["weighted_blend"] == pytest.approx(0.6)
    assert result.aggregate_metrics["weighted_blend_std"] == pytest.approx(0.2828427)


def test_the_run_blend_is_not_the_blend_of_the_axis_medians(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica("x", "y", "z"))

    result = evaluate_run(target, evidence, ScriptedScorer(ROW_A, ROW_B, ROW_ZERO))

    metrics = result.aggregate_metrics
    assert (metrics["adherence"], metrics["realism"], metrics["composition"]) == (0.0, 0.0, 0.0)
    assert metrics["weighted_blend"] == pytest.approx(0.4)
    assert metrics["weighted_blend_std"] == pytest.approx(0.2494438)


def test_one_scored_output_has_zero_spread_and_no_instability_summary(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica("x"))

    result = evaluate_run(target, evidence, ScriptedScorer(ROW_A))

    assert result.aggregate_metrics["weighted_blend_std"] == 0.0
    assert "instability" not in result.details


def test_the_instability_summary_reports_spread_range_counts_and_the_worst_axis(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica("x", "y", "z"))

    result = evaluate_run(target, evidence, ScriptedScorer(ROW_A, ROW_B, ROW_ZERO))

    instability = result.details["instability"]
    assert set(instability) == {"std", "range", "scored", "total", "worst_axis_spread", "bimodal"}
    assert instability["std"] == pytest.approx(0.2494438)
    assert instability["range"] == pytest.approx(0.6)
    assert (instability["scored"], instability["total"]) == (3, 3)
    assert instability["worst_axis_spread"] == pytest.approx(0.4714045)
    json.dumps(result.details)


def test_the_worst_axis_spread_is_the_largest_per_axis_standard_deviation(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica("x", "y"))
    high = {"adherence": 0.9, "realism": 0.5, "composition": 0.5}
    low = {"adherence": 0.1, "realism": 0.5, "composition": 0.5}

    result = evaluate_run(target, evidence, ScriptedScorer(high, low))

    assert result.details["instability"]["worst_axis_spread"] == pytest.approx(0.4)


@pytest.mark.parametrize(
    ("blends", "bimodal"),
    [
        pytest.param([0.1, 0.1, 0.9, 0.9], True, id="two-clusters"),
        pytest.param([0.1, 0.35, 0.55, 0.8], False, id="gap-under-threshold"),
        pytest.param([0.5, 0.5, 0.5, 0.5], False, id="no-range"),
    ],
)
def test_bimodal_is_raised_when_the_gap_between_the_halves_exceeds_a_third_of_the_range(
    target: Path, tmp_path: Path, blends: list[float], bimodal: bool
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", one_per_replica(*"wxyz"))

    result = evaluate_run(target, evidence, ScriptedScorer(*[flat(b) for b in blends]))

    assert result.details["instability"]["bimodal"] is bimodal


def test_a_partial_batch_is_comparable_and_counts_the_decoded_replicas_of_the_total(
    target: Path, tmp_path: Path
) -> None:
    replicas = [[("9", DECODED)], [("9", MISSING)], [("9", DECODED)], [("9", DECODED)]]
    evidence, run = build_replicas(tmp_path / "root", replicas)

    result = evaluate_run(target, evidence, ScriptedScorer(ROW_A, ROW_B, ROW_ZERO))

    assert evidence.comparable is True
    assert result.manifest.state == "complete"
    assert [o.status for o in outputs_of(result.manifest)] == [
        "scored",
        "missing",
        "scored",
        "scored",
    ]
    assert (result.details["instability"]["scored"], result.details["instability"]["total"]) == (
        3,
        4,
    )
    assert result.aggregate_metrics["weighted_blend"] == pytest.approx(0.4)
    assert run.read_status().state == "complete"
    assert ResultsManifest.model_validate_json((run.path / MANIFEST_FILE).read_text()) == (
        result.manifest
    )
