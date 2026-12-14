"""R3 (a), (d), (e), (f), R4 and R5: the checks that read the goal and the policy."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from comfy_opt.core.checks import LONG_PROSE_CHARS, check_target
from tests.support.checks import (
    LONG_TEXT,
    SECRET,
    fresh_target,
    rules,
    set_policy,
    sole,
    target_of,
    write_goal,
    write_sidecar,
)

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_a_freshly_imported_target_has_no_findings(tmp_path: Path) -> None:
    assert check_target(fresh_target(tmp_path)) == ()


def test_a_sidecar_that_holds_values_adds_no_findings(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "trusted": True}])
    write_sidecar(target, prompt=SECRET, pinned_input_values={"3": {"seed": 7}})

    assert check_target(target) == ()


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


def test_a_sidecar_that_does_not_load_is_reported_against_the_sidecar_without_its_content(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_sidecar(target, prompt=SECRET, misspelled_field=SECRET)

    finding = sole(check_target(target))

    assert finding.rule == "goal_invalid"
    assert finding.target == target_of(file="goal.trusted.yaml")
    assert SECRET not in finding.model_dump_json()


def test_a_sidecar_that_lacks_a_trusted_pins_value_is_a_goal_error_not_a_second_finding(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "trusted": True}])
    write_sidecar(target, prompt=SECRET)

    finding = sole(check_target(target))

    assert finding.rule == "goal_invalid"
    assert finding.target == target_of(file="goal.trusted.yaml")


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


def test_long_prose_under_an_unknown_top_level_key_is_a_warning_naming_the_key(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, style_guide=LONG_TEXT)

    finding = sole(check_target(target))

    assert finding.severity == "warning"
    assert finding.rule == "extra_context_long_prose"
    assert finding.target == target_of(file="goal.yaml")
    assert "style_guide" in finding.message
    assert LONG_TEXT[:40] not in finding.message


def test_the_same_prose_under_a_declared_field_draws_nothing(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, notes=LONG_TEXT, prompt=LONG_TEXT)

    assert check_target(target) == ()


def test_the_threshold_is_a_count_of_characters_per_string(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, just_under="x" * (LONG_PROSE_CHARS - 1), at_threshold="x" * LONG_PROSE_CHARS)

    finding = sole(check_target(target))

    assert "at_threshold" in finding.message
    assert "just_under" not in finding.message


def test_many_short_values_do_not_add_up_to_prose(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, tags=["short note"] * 100, labels={f"k{i}": "v" * 50 for i in range(20)})

    assert check_target(target) == ()


def test_prose_nested_inside_an_extra_value_is_found(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, background={"history": ["brief", {"detail": LONG_TEXT}]})

    finding = sole(check_target(target))

    assert finding.rule == "extra_context_long_prose"
    assert "background" in finding.message


def test_each_extra_key_with_long_prose_gets_its_own_warning(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, first_note=LONG_TEXT, second_note=LONG_TEXT)

    findings = check_target(target)

    assert rules(findings) == ["extra_context_long_prose"] * 2
    assert any("first_note" in f.message for f in findings)
    assert any("second_note" in f.message for f in findings)


def test_a_trusted_pin_with_no_sidecar_is_an_error_naming_the_pin(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "trusted": True}])

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "trusted_pin_without_value"
    assert finding.target == target_of(file="goal.yaml", node_id="3", key="seed")
    assert "3" in finding.message and "seed" in finding.message


def test_a_trusted_pin_the_sidecar_supplies_is_not_reported(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "trusted": True}])
    write_sidecar(target, pinned_input_values={"3": {"seed": 4242}})

    assert check_target(target) == ()


def test_an_ordinary_pin_with_a_value_is_not_reported(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "value": 4242}])

    assert check_target(target) == ()


def test_no_finding_carries_a_value_from_the_sidecar(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[{"name": "adherence", "weight": 1}],
        required_elements=[{"name": "castle"}],
        pinned_inputs=[
            {"node_id": "99", "key": "seed", "trusted": True},
            {"node_id": "3", "key": "nope", "trusted": True},
            {"node_id": "3", "key": "cfg", "value": 9},
        ],
        style_guide=LONG_TEXT,
    )
    write_sidecar(
        target,
        prompt=SECRET,
        notes=SECRET,
        axis_descriptions={"adherence": SECRET},
        element_descriptions={"castle": SECRET},
        trusted_variables={"subject": SECRET},
        pinned_input_values={"99": {"seed": SECRET}, "3": {"nope": SECRET}},
    )
    set_policy(
        target,
        primary_metric="sharpness",
        frozen=[{"node_id": "99", "key": "seed"}, {"node_id": "3", "key": "nope"}],
    )

    findings = check_target(target)

    assert rules(findings) == [
        "extra_context_long_prose",
        "freeze_key_unknown",
        "freeze_node_unknown",
        "pin_key_unknown",
        "pin_node_unknown",
        "primary_metric_unknown_axis",
    ]
    assert SECRET not in "".join(f.model_dump_json() for f in findings)
