"""The operator's bounded SDK proof, rehearsed offline with its exact limits.

The live proof runs only on the engineer's authorization, with the operator's ComfyUI and separately
approved model calls. These tests apply the same limits the operator sets (`bound_run` and
`pin_seeds`) to a disposable project and drive the installed `clo optimize` with a scripted
conversation, so the settings the docs name are checked against the installed policy and loop.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from clo.cli.app import app as clo_app
from clo.core.git_ops import get_experiment_log
from clo.models.policy import StopConditions
from typer.testing import CliRunner, Result

from tests.smoke.operator import PROOF_STOP_CONDITIONS, SEED_VALUE, bound_run, pin_seeds
from tests.support.attempts import advertised, drifted, records
from tests.support.scripted_sdk import Step, scripted_run
from tests.support.sdk_project import Judgment, Project, build_project, manifest_of
from tests.support.targets import commit_all, load_yaml
from tests.test_sdk_loop import RECORDED, RUN, edited

SEED_INPUTS = [{"node_id": "3", "key": "seed"}]
RUN_LIMIT = 1
"""The most submissions the proof may make: one baseline and one subsequent submission."""

runner = CliRunner()


def bounded_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, judgments: list[Judgment]
) -> Project:
    """A project set up as the proof is: the limits and the seed 42 pin committed before the run."""
    project = build_project(tmp_path, monkeypatch, judgments)
    bound_run(project.path)
    pin_seeds(project.path, SEED_INPUTS)
    commit_all(project.path)
    return project


def optimize(project: Path) -> Result:
    return runner.invoke(clo_app, ["optimize", "-d", str(project), "-o", "json", "--run-id", RUN])


def cfg_edit() -> Step:
    return edited("surfaces/sampler.yaml", lambda d: d["3"].update(cfg=7))


def test_the_proof_limits_are_settings_the_installed_policy_accepts_and_reads_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = bounded_project(tmp_path, monkeypatch, [Judgment(0.0)])

    written = load_yaml(project.path / "clo" / "policy.yaml")["stop_conditions"]
    conditions = StopConditions.model_validate(written)

    assert written == PROOF_STOP_CONDITIONS
    assert (conditions.max_iterations, conditions.max_abandoned_iterations) == (1, 1)
    assert (conditions.repair_attempts_cap, conditions.check_retry_cap) == (0, 0)
    assert conditions.model_dump().keys() >= PROOF_STOP_CONDITIONS.keys()


def test_one_measured_submission_after_the_baseline_completes_at_the_limit_with_seed_42(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = bounded_project(tmp_path, monkeypatch, [Judgment(0.0), Judgment(0.4)])

    with scripted_run(monkeypatch, project.path, {"exp-001": [cfg_edit()]}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 0, result.stderr
    scripted.assert_clean()
    outcome = json.loads(result.stdout)
    assert (outcome["status"], outcome["completion_reason"]) == ("completed", "budget_exhausted")
    assert outcome["total_experiments"] == 1
    assert "max_iterations reached (1)" in json.dumps(outcome)
    assert scripted.model.turns_of("exp-001") == ["opening", "evaluation"]
    submitted = project.comfy.submitted
    assert len(submitted) == project.comfy.calls.count("submit") == RUN_LIMIT + 1
    assert {g["3"]["inputs"]["seed"] for g in submitted} == {SEED_VALUE}
    [record] = get_experiment_log(RECORDED, cwd=project.path)
    assert (record.outcome, record.eligible, record.check_retries, record.repairs) == (
        "measured",
        True,
        0,
        0,
    )
    assert record.evidence_ref is not None
    manifest = manifest_of(project.path, record.evidence_ref)
    [replica] = manifest["replicas"]
    assert replica["seeds"] == {"3.seed": SEED_VALUE}
    [output] = replica["outputs"]
    assert (project.path / record.evidence_ref / output["file"]).is_file()
    # The baseline and the measured proposal were both measured after their execution settled:
    # every file each attempt record advertised still holds the digest it recorded.
    assert len(records(project.path)) == 2
    assert advertised(project.path) and drifted(project.path) == {}


def test_a_rejected_proposal_gets_no_correction_and_no_render_and_ends_the_run_unmeasured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = bounded_project(tmp_path, monkeypatch, [Judgment(0.0), Judgment(0.4)])
    frozen = edited("surfaces/sampler.yaml", lambda d: d["3"].update(steps=30))

    with scripted_run(monkeypatch, project.path, {"exp-001": [frozen, cfg_edit()]}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 0, result.stderr
    outcome = json.loads(result.stdout)
    assert outcome["total_experiments"] == 0
    assert "max_abandoned_iterations reached (1)" in json.dumps(outcome)
    assert scripted.model.turns_of("exp-001") == ["opening"]  # no correction turn, no evaluation
    [abandoned] = outcome["experiments"]
    assert (abandoned["outcome"], abandoned["abandon_reason"]) == ("abandoned", "check_burnout")
    assert abandoned["evidence_ref"] is None and abandoned["primary_after"] is None
    assert len(project.comfy.submitted) == 1  # the baseline alone


def test_a_failed_submission_is_counted_apart_from_measurements_and_is_not_repaired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = bounded_project(tmp_path, monkeypatch, [Judgment(0.0), Judgment(0.4)])
    missing = edited("surfaces/model.yaml", lambda d: d["4"].update(ckpt_name="gone.ckpt"))

    with scripted_run(monkeypatch, project.path, {"exp-001": [missing, cfg_edit()]}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 0, result.stderr
    outcome = json.loads(result.stdout)
    assert outcome["total_experiments"] == 0
    assert project.comfy.calls.count("submit") == RUN_LIMIT + 1  # the baseline and one attempt
    assert len(project.comfy.submitted) == 1  # only the baseline was accepted and measured
    assert len(project.analyst.requests) == 1
    assert scripted.model.turns_of("exp-001") == ["opening"]  # not told to repair
    [abandoned] = outcome["experiments"]
    assert (abandoned["outcome"], abandoned["abandon_reason"]) == ("abandoned", "repair_burnout")
    assert abandoned["evidence_ref"] is None and abandoned["primary_after"] is None
