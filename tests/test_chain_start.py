"""R2, R5a: the checks the chain's first run makes before it claims a directory or calls anything.

They run against real git in a temporary target. The order is fixed, so a missing setting is
named before a git fault is looked for: role endpoints configured, each key variable set and
non-empty, the working tree clean, the output directory ignored. A refusal names paths and
variables, never file content or a key.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.platform_schemas import PlatformConfig
from tests.support.checks import fresh_target
from tests.support.optimize import (
    FRONTIER_KEY_ENV,
    LOCAL_KEY_ENV,
    configure_target,
    git,
    role_endpoints,
)
from tests.support.targets import commit_all

pytestmark = pytest.mark.usefixtures("isolated_git")

KEYS = {FRONTIER_KEY_ENV: "frontier-key-value", LOCAL_KEY_ENV: "local-key-value"}


def check(
    target: Path,
    *,
    endpoints: bool = True,
    environ: Mapping[str, str] = KEYS,
    output: str = "clo/output/r1/baseline",
) -> None:
    from comfy_opt.core.chain_start import check_chain_start

    config = PlatformConfig.model_validate(
        {"role_endpoints": role_endpoints()} if endpoints else {}
    )
    check_chain_start(target, config, target / output, environ)


def refusal(target: Path, **kwargs: object) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        check(target, **kwargs)  # type: ignore[arg-type]
    return raised.value


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    configure_target(target, endpoints=role_endpoints())
    return target


def test_a_configured_clean_target_with_an_ignored_output_directory_passes(target: Path) -> None:
    check(target)


def test_missing_role_endpoints_are_named_before_any_git_fault_is_looked_for(
    target: Path,
) -> None:
    (target / "stray.txt").write_text("x")

    assert refusal(target, endpoints=False).code == "role_endpoints_missing"


@pytest.mark.parametrize("value", [None, ""])
def test_a_key_variable_that_is_unset_or_empty_is_named_without_any_value(
    target: Path, value: str | None
) -> None:
    environ = {**KEYS, LOCAL_KEY_ENV: value} if value is not None else {FRONTIER_KEY_ENV: "k"}

    error = refusal(target, environ=environ)

    assert error.code == "endpoint_key_missing"
    assert LOCAL_KEY_ENV in error.message and "local-key-value" not in error.message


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
    (target / ".gitignore").write_text("goal.trusted.yaml\noutput/\n*.log\n")
    commit_all(target)
    (target / "debug.log").write_text("noise")
    (target / "goal.trusted.yaml").write_text("trusted_variables: {}\n")

    check(target)


def test_an_output_directory_that_is_not_ignored_is_refused_naming_its_path(
    target: Path,
) -> None:
    (target / ".gitignore").write_text("goal.trusted.yaml\n")
    commit_all(target)

    error = refusal(target)

    assert error.code == "output_not_ignored"
    assert "clo/output/r1/baseline" in error.message


def test_the_output_directory_is_judged_before_it_exists(target: Path) -> None:
    assert not (target / "clo" / "output").exists()

    check(target)

    assert not (target / "clo" / "output").exists()
