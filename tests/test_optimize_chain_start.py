"""R2 and R5: what `clo optimize` checks when the chain starts, before anything runs.

Optimus has no chain-start hook, so the adapter's first iteration-path run, the baseline, makes
the checks. By then optimus has created its experiment branch and an empty start commit; the
original branch is untouched. A refusal happens before ComfyUI is called, any role is called or
a run directory is claimed. A target may share its repository with a consumer's files, so a
refusal names the paths and the variables and never their content.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from tests.support.checks import fresh_target
from tests.support.optimize import (
    LOCAL_KEY,
    LOCAL_KEY_ENV,
    chain_target,
    configure_target,
    current_branch,
    experiment_branch,
    fake_models,
    git,
    optimize,
    output_dir,
    role_endpoints,
    subjects,
    use_comfyui,
    use_models,
)
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("chain_environment")

CONSUMER_SECRET = "consumer-private-note"


def run_chain(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, FakeRunSource, Any]:
    """Run the chain and return its result, the scripted ComfyUI and the mocked models."""
    source = FakeRunSource()
    use_comfyui(monkeypatch, source)
    models = use_models(monkeypatch, fake_models())
    return optimize(target), source, models


def assert_refused_before_anything_ran(
    result: Any, source: FakeRunSource, models: Any, target: Path, code: str
) -> ComfyOptError:
    assert result.exit_code != 0
    assert isinstance(result.exception, ComfyOptError)
    assert result.exception.code == code
    assert source.calls == [] and models.calls == []
    assert not output_dir(target, "baseline").exists()
    assert not [s for s in subjects(target, experiment_branch()) if s.startswith("clo-exp")]
    return result.exception


# R5a: a target that shares a consumer's repository


def test_an_untracked_consumer_file_refuses_the_chain_and_is_named_without_its_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    (target / "consumer_notes.md").write_text(CONSUMER_SECRET)

    error = assert_refused_before_anything_ran(
        *run_chain(target, monkeypatch), target, "target_not_clean"
    )

    assert "consumer_notes.md" in error.message
    assert CONSUMER_SECRET not in error.message + str(error.details)


def test_an_uncommitted_edit_to_a_tracked_consumer_file_refuses_the_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def add_consumer_code(target: Path) -> None:
        (target / "app").mkdir()
        (target / "app" / "main.py").write_text("print('hello')\n")

    target = chain_target(tmp_path, customize=add_consumer_code)
    (target / "app" / "main.py").write_text("print('edited')\n")

    error = assert_refused_before_anything_ran(
        *run_chain(target, monkeypatch), target, "target_not_clean"
    )

    assert "app/main.py" in error.message


def test_committed_and_ignored_consumer_files_are_tolerated_and_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def add_consumer_files(target: Path) -> None:
        (target / "app").mkdir()
        (target / "app" / "main.py").write_text("print('hello')\n")

    target = chain_target(tmp_path, customize=add_consumer_files, ignore=("*.log", "scratch/"))
    (target / "debug.log").write_text("noise")
    (target / "scratch").mkdir()
    (target / "scratch" / "x.txt").write_text("noise")
    before = {p: (target / p).read_text() for p in ("app/main.py", "debug.log", "scratch/x.txt")}

    result, source, _ = run_chain(target, monkeypatch)

    assert result.exit_code == 0, result.output
    assert len(source.submitted) == 2 * 4  # baseline and one iteration, four replicas each
    assert {p: (target / p).read_text() for p in before} == before
    committed = git(target, "ls-tree", "-r", "--name-only", experiment_branch()).splitlines()
    assert "app/main.py" in committed
    assert "debug.log" not in committed and not [p for p in committed if p.startswith("scratch")]
    assert git(target, "status", "--porcelain") == ""


def test_an_output_directory_git_does_not_ignore_refuses_the_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = fresh_target(tmp_path)
    (target / ".gitignore").write_text("goal.trusted.yaml\n")
    configure_target(target, endpoints=role_endpoints())

    error = assert_refused_before_anything_ran(
        *run_chain(target, monkeypatch), target, "output_not_ignored"
    )

    assert "clo/output" in error.message


def test_the_original_branch_is_untouched_by_a_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    (target / "consumer_notes.md").write_text(CONSUMER_SECRET)
    original = current_branch(target)
    before = git(target, "rev-parse", original)

    run_chain(target, monkeypatch)

    assert git(target, "rev-parse", original) == before
    assert subjects(target, experiment_branch())[0].startswith("clo: start run")


# R3, R2: configuration the chain needs, checked at the start


def test_a_target_without_role_endpoints_is_refused_naming_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path, endpoints=None)

    error = assert_refused_before_anything_ran(
        *run_chain(target, monkeypatch), target, "role_endpoints_missing"
    )

    assert "role_endpoints" in error.message


def test_an_unset_key_variable_is_refused_naming_the_variable_and_no_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    monkeypatch.delenv(LOCAL_KEY_ENV)

    error = assert_refused_before_anything_ran(
        *run_chain(target, monkeypatch), target, "endpoint_key_missing"
    )

    assert LOCAL_KEY_ENV in error.message
    assert LOCAL_KEY not in error.message


def test_an_empty_key_variable_is_refused_like_an_unset_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = chain_target(tmp_path)
    monkeypatch.setenv(LOCAL_KEY_ENV, "")

    assert_refused_before_anything_ran(
        *run_chain(target, monkeypatch), target, "endpoint_key_missing"
    )
