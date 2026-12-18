"""R3 (a), (d), (e), (f), R4 and R5: the checks that read the goal and the policy."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from comfy_opt.core.checks import check_target
from tests.support.checks import (
    fresh_target,
    rules,
    set_policy,
    sole,
    target_of,
    write_goal,
)

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_a_freshly_imported_target_has_no_findings(tmp_path: Path) -> None:
    assert check_target(fresh_target(tmp_path)) == ()


def test_checking_reads_files_and_changes_nothing(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "99", "key": "seed"}])

    first = check_target(target)
    status = subprocess.run(
        ["git", "-C", str(target), "status", "--porcelain"], capture_output=True, text=True
    )

    assert first == check_target(target)
    assert status.stdout.split() == ["M", "clo/policy.yaml"]


@pytest.mark.parametrize(
    "damage",
    [
        lambda t: (t / "goal.yaml").unlink(),
        lambda t: (t / "goal.yaml").write_text("axes: [unterminated\n"),
        lambda t: (t / "goal.yaml").write_text("task_type: text_to_image\n"),
        lambda t: (t / "goal.yaml").write_text("- not\n- a mapping\n"),
    ],
    ids=["missing", "not yaml", "no axes", "not a mapping"],
)
def test_a_goal_that_does_not_load_is_an_error_finding_naming_the_file(
    tmp_path: Path, damage: Callable[[Path], object]
) -> None:
    target = fresh_target(tmp_path)
    damage(target)

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "goal_invalid"
    assert finding.target == target_of(file="goal.yaml")
    assert finding.message


def test_a_goal_that_does_not_load_skips_only_the_goal_dependent_checks(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "goal.yaml").unlink()
    set_policy(target, primary_metric="sharpness", frozen=[{"node_id": "99", "key": "seed"}])

    assert rules(check_target(target)) == ["freeze_node_unknown", "goal_invalid"]


@pytest.mark.parametrize("metric", ["weighted_blend", "placeholder_axis"])
def test_the_blend_and_a_declared_axis_are_valid_primary_metrics(
    tmp_path: Path, metric: str
) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, primary_metric=metric)

    assert check_target(target) == ()


def test_a_primary_metric_naming_an_axis_the_goal_does_not_declare_is_an_error(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, primary_metric="sharpness")

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "primary_metric_unknown_axis"
    assert finding.target == target_of(file="clo/policy.yaml")
    assert "sharpness" in finding.message


def test_an_axis_declared_after_the_edit_makes_the_metric_valid(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, primary_metric="sharpness")
    write_goal(
        target,
        axes=[
            {"name": "adherence", "description": "Follows the prompt", "weight": 2},
            {"name": "sharpness", "description": "Edges are crisp", "weight": 1},
        ],
    )

    assert check_target(target) == ()


def test_a_policy_with_a_malformed_freeze_is_one_error_that_skips_the_metric_and_freeze_checks(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, primary_metric="sharpness", frozen=[{"node_id": "3"}])

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "policy_invalid"
    assert finding.target == target_of(file="clo/policy.yaml")
    assert "frozen entry #0" in finding.message


def test_a_missing_policy_file_is_a_policy_error(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "clo" / "policy.yaml").unlink()

    finding = sole(check_target(target))

    assert finding.rule == "policy_invalid"
    assert finding.target == target_of(file="clo/policy.yaml")


def test_an_ordinary_pin_with_a_value_is_not_reported(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "value": 4242}])

    assert check_target(target) == ()

