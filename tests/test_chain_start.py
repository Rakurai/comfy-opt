"""The checks the chain's first run makes before it claims a directory or calls anything.

They run against real git in a temporary target: the working tree is clean and the output
directory is ignored. A refusal names paths, never file content.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from tests.support.checks import fresh_target
from tests.support.optimize import configure_target, git, role_endpoints
from tests.support.targets import commit_all

pytestmark = pytest.mark.usefixtures("isolated_git")


def check(target: Path, *, output: str = "clo/output/r1/baseline") -> None:
    from comfy_opt.core.chain_start import check_chain_start

    check_chain_start(target, target / output)


def refusal(target: Path) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        check(target)
    return raised.value


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    configure_target(target, endpoints=role_endpoints())
    return target


def test_a_configured_clean_target_with_an_ignored_output_directory_passes(target: Path) -> None:
    check(target)


def test_untracked_modified_and_staged_paths_are_each_named(target: Path) -> None:
    (target / "untracked.md").write_text("secret one")
    (target / "template.json").write_text("{}\n")
    (target / "staged.txt").write_text("secret two")
    git(target, "add", "staged.txt")

    error = refusal(target)

    assert error.code == "target_not_clean"
    for path in ("untracked.md", "template.json", "staged.txt"):
        assert path in error.message
    assert "secret" not in error.message + str(error.details)


def test_a_path_with_a_space_or_a_rename_is_named_as_the_path_not_as_status_syntax(
    target: Path,
) -> None:
    (target / "my notes.md").write_text("x")
    git(target, "mv", "AGENTS.md", "brief.md")

    error = refusal(target)

    assert "my notes.md" in error.message and "brief.md" in error.message
    assert "->" not in error.message and '"' not in error.message


def test_ignored_files_do_not_make_the_target_unclean(target: Path) -> None:
    (target / ".gitignore").write_text("output/\n*.log\n")
    commit_all(target)
    (target / "debug.log").write_text("noise")

    check(target)


def test_an_output_directory_that_is_not_ignored_is_refused_naming_its_path(
    target: Path,
) -> None:
    (target / ".gitignore").write_text("*.log\n")
    commit_all(target)

    error = refusal(target)

    assert error.code == "output_not_ignored"
    assert "clo/output/r1/baseline" in error.message


def test_the_output_directory_is_judged_before_it_exists(target: Path) -> None:
    assert not (target / "clo" / "output").exists()

    check(target)

    assert not (target / "clo" / "output").exists()
