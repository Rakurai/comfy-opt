"""R5, R6, R7: the plugin evaluator scores comparable evidence and writes the manifest.

Expected numbers are worked by hand from the goal's weights (3, 1, 1 normalize to 0.6, 0.2,
0.2) and a scripted scorer, not read back from the stub. The stub itself is pinned separately.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.run_record import (
    Failure,
)
from comfy_opt.evaluator import evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.critics import ScriptedCritic
from tests.support.evidence import DECODED, MISSING, UNDECODED, build_run
from tests.support.goals import axis
from tests.support.scoring import ScriptedScorer

pytestmark = pytest.mark.usefixtures("isolated_git")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 3), axis("realism", 1), axis("composition", 1)])
    return target


@pytest.mark.parametrize(
    "failure",
    [
        Failure(phase="submit", code="comfy_rejected", message="ComfyUI rejected the graph"),
        Failure(phase="runtime", message="out of memory", node_id="3"),
    ],
)
def test_a_failed_run_has_no_scores_a_failed_manifest_and_a_failed_status(
    target: Path, tmp_path: Path, failure: Failure
) -> None:
    evidence, run = build_run(tmp_path / "root", (("9", MISSING),), failure=failure)

    result = evaluate_run(target, evidence, ScriptedCritic.uniform())

    assert result.aggregate_metrics == {}
    assert result.manifest.state == "failed"
    assert result.manifest.failure is not None
    assert result.manifest.failure.phase == failure.phase
    [output] = result.manifest.replicas[0].outputs
    assert (output.status, output.scores, output.file) == ("missing", None, None)
    assert run.read_status().state == "failed"
    assert result.details["failure"]["phase"] == failure.phase
    assert result.details["failure"]["message"] == failure.message


def test_an_undecodable_output_among_decoded_ones_is_a_render_failure_and_the_rest_score(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root", (("9", DECODED), ("20", UNDECODED), ("21", MISSING)))
    scorer = ScriptedScorer({"adherence": 0.5, "realism": 0.5, "composition": 0.5})

    result = evaluate_run(target, evidence, scorer)

    statuses = [o.status for o in result.manifest.replicas[0].outputs]
    assert statuses == ["scored", "render_failed", "missing"]
    assert len(scorer.seen) == 1
    assert result.aggregate_metrics["weighted_blend"] == pytest.approx(0.5)
    assert result.manifest.state == "complete"
