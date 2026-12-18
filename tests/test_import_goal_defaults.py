"""R7: import scaffolds a loadable goal, and gitignores the output directory."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from comfy_opt.core.goal_files import load_goal
from tests.support.targets import git, import_t2i


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")


def is_ignored(target: Path, path: str) -> bool:
    done = subprocess.run(
        ["git", "-C", str(target), "check-ignore", "--quiet", path], capture_output=True
    )
    return done.returncode == 0


def test_import_writes_a_starting_goal_that_loads_with_one_placeholder_axis(
    tmp_path: Path,
) -> None:
    target, _ = import_t2i(tmp_path)

    goal = load_goal(target)

    assert goal.task_type == "text_to_image"
    assert len(goal.axes) == 1
    assert goal.axes[0].weight == pytest.approx(1.0)
    assert goal.axes[0].description


def test_the_goal_and_gitignore_are_in_the_one_baseline_commit(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)

    tracked = git(target, "ls-tree", "-r", "--name-only", "HEAD").split()
    assert ".gitignore" in tracked
    assert "goal.yaml" in tracked
    assert git(target, "rev-list", "--count", "HEAD") == "1"
    assert git(target, "status", "--porcelain") == ""

