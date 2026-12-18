"""R1, R2, R3: one `clo optimize` iteration through optimus's own loop, offline.

The chain runs on real git against an imported target. ComfyUI is a scripted facade and the
models are mocked at optimus's client boundary, so the tests see what a live chain would leave.
Optimus makes a baseline run before the first iteration and then one run per iteration; both
come to the adapter's run with an output directory.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from tests.support.optimize import (
    FAILURE,
    LESSON,
    PROPOSER,
    SUCCESS,
    SourceThatFailsFrom,
    chain_target,
    current_branch,
    edit_the_worktree_surface,
    experiment_branch,
    fake_models,
    git,
    head_message,
    optimize,
    output_dir,
    subjects,
    use_comfyui,
    use_models,
)
from tests.support.run_source import FakeRunSource

DEFAULT_REPLICAS = 4

pytestmark = pytest.mark.usefixtures("chain_environment")


def run_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, FakeRunSource, Any, Any]:
    target = chain_target(tmp_path)
    source = FakeRunSource()
    use_comfyui(monkeypatch, source)
    models = use_models(monkeypatch, fake_models())
    return target, source, models, optimize(target)


def status_of(target: Path, name: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((output_dir(target, name) / "status.json").read_text())
    return document


# R1: the iteration path


def test_one_iteration_commits_evaluator_prose_and_metrics_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target, source, _, result = run_chain(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    log = subjects(target, experiment_branch())
    assert [s.split(":")[0] for s in log[:2]] == ["clo-exp", "clo"]
    sha = git(target, "rev-parse", experiment_branch())
    message = head_message(target, experiment_branch())
    assert LESSON in message
    assert "CLO-Primary-Metric: weighted_blend" in message
    assert "CLO-Primary-After: 0.0" in message
    assert git(target, "show", "--stat", "--format=", sha) == ""
    assert len(source.submitted) == 2 * DEFAULT_REPLICAS


def test_the_baseline_and_the_iteration_draw_their_own_seeds_from_their_run_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target, source, _, result = run_chain(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output

    def drawn(name: str) -> list[int]:
        manifest = json.loads((output_dir(target, name) / "manifest.json").read_text())
        return [r["seeds"]["3.seed"] for r in manifest["replicas"]]

    baseline, iteration = drawn("baseline"), drawn("exp-001")
    assert len(set(baseline)) == len(set(iteration)) == DEFAULT_REPLICAS
    assert not set(baseline) & set(iteration)
    assert [g["3"]["inputs"]["seed"] for g in source.submitted] == baseline + iteration


def test_raw_media_and_logs_stay_in_the_ignored_output_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target, _, _, result = run_chain(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    iteration = output_dir(target, "exp-001")
    assert (iteration / "outputs" / "replica-0" / "9-0" / "ComfyUI_00001_.png").is_file()
    expected_log = "\n".join(["got prompt\nPrompt executed in 1.2 seconds"] * DEFAULT_REPLICAS)
    assert (iteration / "logs.txt").read_text() == expected_log
    assert (iteration / "manifest.json").is_file()
    assert (status_of(target, "exp-001")["run_id"], status_of(target, "exp-001")["state"]) == (
        "exp-001",
        "complete",
    )
    assert status_of(target, "baseline")["state"] == "complete"
    tracked = git(target, "ls-tree", "-r", "--name-only", experiment_branch()).splitlines()
    assert not [path for path in tracked if path.startswith("clo/output")]
    assert not [path for path in tracked if path.endswith((".png", ".txt", ".jsonl"))]
    assert git(target, "status", "--porcelain", "--untracked-files=all") == ""


def test_the_iteration_runs_the_worktree_the_proposer_edited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    source = FakeRunSource()
    use_comfyui(monkeypatch, source)
    models = fake_models()
    models.before_answer[PROPOSER] = edit_the_worktree_surface(target, steps=7)
    use_models(monkeypatch, models)

    result = optimize(target)

    assert result.exit_code == 0, result.output
    steps = [graph["3"]["inputs"]["steps"] for graph in source.submitted]
    assert steps == [20] * DEFAULT_REPLICAS + [7] * DEFAULT_REPLICAS


def test_a_run_whose_directory_was_used_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    use_comfyui(monkeypatch, FakeRunSource())
    models = use_models(monkeypatch, fake_models())
    first = optimize(target)
    assert first.exit_code == 0, first.output
    calls_before = len(models.calls)

    second = optimize(target)

    assert second.exit_code != 0
    assert isinstance(second.exception, ComfyOptError)
    assert second.exception.code == "run_id_reused"
    assert len(models.calls) == calls_before


# R2: fail fast, and failure per iteration


def test_an_unreachable_comfyui_at_chain_start_fails_before_the_planner_and_commits_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    before = git(target, "rev-parse", "HEAD")
    original = current_branch(target)
    source = FakeRunSource(faults={"check_reachable": ComfyUnreachableError("connection refused")})
    use_comfyui(monkeypatch, source)
    models = use_models(monkeypatch, fake_models())

    result = optimize(target)

    assert result.exit_code != 0
    assert isinstance(result.exception, ComfyOptError)
    assert result.exception.code == "comfy_unreachable"
    assert "http://localhost:8188" in result.exception.message
    assert models.calls == []
    assert source.submitted == []
    assert git(target, "rev-parse", original) == before
    assert subjects(target, experiment_branch())[1:] == subjects(target, original)
    assert subjects(target, experiment_branch())[0].startswith("clo: start run")
    assert status_of(target, "baseline")["failure"]["phase"] == "unreachable"


def test_an_unreachable_comfyui_during_an_iteration_is_recorded_and_takes_the_failure_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    source = SourceThatFailsFrom(
        "check_reachable", 2, lambda: ComfyUnreachableError("connection lost")
    )
    use_comfyui(monkeypatch, source)
    models = use_models(monkeypatch, fake_models())

    result = optimize(target)

    assert result.exit_code == 0, result.output
    status = status_of(target, "exp-001")
    assert (status["state"], status["failure"]["phase"]) == ("failed", "unreachable")
    assert len(source.submitted) == DEFAULT_REPLICAS
    assert FAILURE in models.agents() and SUCCESS not in models.agents()
    message = head_message(target, experiment_branch())
    assert "CLO-Outcome: revise" in message
    assert "CLO-Primary-After: N/A" in message
    assert git(target, "status", "--porcelain", "--untracked-files=all") == ""


def test_a_graph_comfyui_rejects_during_an_iteration_takes_the_same_path_with_phase_submit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    def rejection() -> Exception:
        return ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow")

    use_comfyui(monkeypatch, SourceThatFailsFrom("submit", 5, rejection))
    models = use_models(monkeypatch, fake_models())

    result = optimize(target)

    assert result.exit_code == 0, result.output
    status = status_of(target, "exp-001")
    assert (status["state"], status["failure"]["phase"]) == ("failed", "submit")
    assert FAILURE in models.agents() and SUCCESS not in models.agents()
    assert not (output_dir(target, "exp-001") / "manifest.json").exists()


def test_the_failure_evaluator_is_told_the_phase_and_message_of_the_failed_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    source = SourceThatFailsFrom(
        "check_reachable", 2, lambda: ComfyUnreachableError("connection lost")
    )
    use_comfyui(monkeypatch, source)
    models = use_models(monkeypatch, fake_models())

    assert optimize(target).exit_code == 0

    [prompt] = models.prompts(FAILURE)
    assert "unreachable" in prompt
    assert "connection lost" in prompt


