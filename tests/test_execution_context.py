"""R1 (no legacy execution path): `run` follows the context optimus supplies for an execution.

Optimus gives an optimization execution a run and experiment identity and a fresh output leaf per
attempt, which the platform must claim with `claim_output_leaf`. This slice proves only that the
single execution path honors that context: the leaf is claimed and an existing one refused
without touching it, and seeds follow the run and experiment, never the attempt or the leaf name.
Optimization-specific proof (repair, history, measured parents) belongs to the next slice.
ComfyUI is a scripted facade.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from clo.adapters.base_adapter import OutputClaimError
from clo.models.evaluation import ExecutionConfig

from tests.support.adapter import make_adapter, optimus_context, tree_snapshot
from tests.support.checks import fresh_target
from tests.support.models import ModelConnector
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID"):
        monkeypatch.delenv(name, raising=False)
    return fresh_target(tmp_path)


def context(target: Path, tmp_path: Path, experiment: str, attempt: str) -> ExecutionConfig:
    experiment_dir = target / "clo" / "output" / "run-1" / experiment
    return ExecutionConfig(
        policy_path=tmp_path / "policy.yaml",
        trace_dir=tmp_path / "traces",
        project_dir=target,
        run_id="run-1",
        experiment_id=experiment,
        attempt_id=attempt,
        experiment_dir=experiment_dir,
        output_dir=experiment_dir / attempt,
    )


def execute(target: Path, config: ExecutionConfig) -> FakeRunSource:
    source = FakeRunSource()
    manifest = optimus_context(target).manifest
    output = make_adapter(ModelConnector(source)).run(target, manifest, config)
    assert output.exit_code == 0
    return source


def drawn(source: FakeRunSource) -> list[int]:
    return [graph["3"]["inputs"]["seed"] for graph in source.submitted]


def test_the_assigned_leaf_is_claimed_and_holds_the_evidence_of_the_execution(
    target: Path, tmp_path: Path
) -> None:
    config = context(target, tmp_path, "exp-1", "attempt-001")

    execute(target, config)

    assert config.output_dir is not None
    assert (config.output_dir / "status.json").is_file()
    assert list((config.output_dir / "outputs").rglob("*.png"))


def test_a_leaf_that_already_exists_is_refused_and_nothing_in_it_changes(
    target: Path, tmp_path: Path
) -> None:
    config = context(target, tmp_path, "exp-1", "attempt-001")
    assert config.output_dir is not None
    config.output_dir.mkdir(parents=True)
    (config.output_dir / "earlier.png").write_bytes(b"an earlier attempt's media")
    before = tree_snapshot(config.output_dir)
    source = FakeRunSource()
    manifest = optimus_context(target).manifest

    with pytest.raises(OutputClaimError):
        make_adapter(ModelConnector(source)).run(target, manifest, config)

    assert tree_snapshot(config.output_dir) == before
    assert source.submitted == []


def test_seeds_follow_the_run_and_experiment_and_not_the_attempt(
    target: Path, tmp_path: Path
) -> None:
    first = drawn(execute(target, context(target, tmp_path, "exp-1", "attempt-001")))
    repaired = drawn(execute(target, context(target, tmp_path, "exp-1", "attempt-002")))
    other = drawn(execute(target, context(target, tmp_path, "exp-2", "attempt-001")))
    baseline = drawn(execute(target, context(target, tmp_path, "baseline", "attempt-001")))

    assert len(first) == len(set(first)) == 4
    assert repaired == first
    assert not set(other) & set(first)
    assert not set(baseline) & (set(first) | set(other))


def test_the_execution_does_not_depend_on_the_working_tree_being_clean(
    target: Path, tmp_path: Path
) -> None:
    (target / "notes.txt").write_text("uncommitted\n")

    source = execute(target, context(target, tmp_path, "exp-1", "attempt-001"))

    assert len(source.submitted) == 4
