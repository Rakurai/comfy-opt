"""E12: `platform_config.bimodality_threshold` reaches the evaluator's instability summary.

At the default 0.3 the blends below are not bimodal (gap 0.2 against a range of 0.7); a lower
threshold raises the flag, so the verdict shows the override was read.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from clo.models.evaluation import ExecutionConfig, RunnerOutput

from comfy_opt.core.run_record import RunEvidence
from comfy_opt.evaluator import evaluate_run
from tests.support.adapter import make_adapter, optimus_context
from tests.support.checks import fresh_target, write_goal
from tests.support.evidence import DECODED, build_replicas
from tests.support.goals import axis
from tests.support.scoring import ScriptedScorer, flat
from tests.support.standalone import set_platform_config

pytestmark = pytest.mark.usefixtures("isolated_git")

BLENDS = [0.1, 0.35, 0.55, 0.8]  # gap between the halves 0.2, range 0.7


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 3), axis("realism", 1), axis("composition", 1)])
    return target


def evidence_of(tmp_path: Path) -> RunEvidence:
    evidence, _ = build_replicas(
        tmp_path / "root", [[("9", DECODED, identity)] for identity in "wxyz"]
    )
    return evidence


def scorer() -> ScriptedScorer:
    return ScriptedScorer(*[flat(b) for b in BLENDS])


def test_the_default_threshold_leaves_a_modest_gap_unflagged(target: Path, tmp_path: Path) -> None:
    result = evaluate_run(target, evidence_of(tmp_path), scorer())

    assert result.details["instability"]["bimodal"] is False


def test_an_overridden_threshold_changes_the_verdict(target: Path, tmp_path: Path) -> None:
    result = evaluate_run(target, evidence_of(tmp_path), scorer(), bimodality_threshold=0.2)

    assert result.details["instability"]["bimodal"] is True


def test_the_adapter_passes_the_manifest_threshold_to_the_evaluator(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_platform_config(target, bimodality_threshold=0.2)
    seen: dict[str, Any] = {}

    def spy(target: Path, evidence: RunEvidence, analyst: Any = None, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return evaluate_run(target, evidence, scorer(), **kwargs)

    monkeypatch.setattr("comfy_opt.adapter.evaluate_run", spy)
    evidence = evidence_of(tmp_path)
    output = RunnerOutput(
        exit_code=0, stdout=evidence.logs, stderr=None, artifacts=evidence.to_artifacts()
    )

    config = ExecutionConfig(
        policy_path=target / "clo" / "policy.yaml", trace_dir=tmp_path / "traces"
    )

    result = make_adapter().evaluate(output, target, optimus_context(target).manifest, config)

    assert seen["bimodality_threshold"] == 0.2
    assert result.details["instability"]["bimodal"] is True
    json.dumps(result.details)
