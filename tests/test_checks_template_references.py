"""R3 (b) and (c): surfaces, freezes and pins agree with the template; unreadable files report."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.checks import check_target
from tests.support.checks import (
    LONG_TEXT,
    edit_surface,
    fresh_target,
    rules,
    set_policy,
    sole,
    target_of,
    write_goal,
)

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_a_surface_entry_for_a_node_the_template_lacks_is_an_error(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "misc.yaml", lambda doc: doc.update({"99": {"strength": 1}}))

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "surface_node_unknown"
    assert finding.target == target_of(file="surfaces/misc.yaml", node_id="99")


def test_a_surface_entry_for_a_key_the_node_lacks_is_an_error(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"bogus": 1}))

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "surface_key_unknown"
    assert finding.target == target_of(file="surfaces/sampler.yaml", node_id="3", key="bogus")


def test_a_surface_entry_for_a_connection_is_an_error(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"model": "x"}))

    finding = sole(check_target(target))

    assert finding.rule == "surface_key_unknown"
    assert finding.target == target_of(file="surfaces/sampler.yaml", node_id="3", key="model")


def test_a_template_value_input_missing_from_the_surfaces_is_an_error(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].pop("cfg"))

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "template_input_unsurfaced"
    assert finding.target == target_of(file="template.json", node_id="3", key="cfg")


def test_a_removed_surface_file_reports_each_input_it_held(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "surfaces" / "prompts.yaml").unlink()

    findings = check_target(target)

    assert rules(findings) == ["template_input_unsurfaced"] * 2
    assert {(f.target.node_id, f.target.key) for f in findings} == {("6", "text"), ("7", "text")}


def test_moving_a_node_to_another_surface_file_is_not_a_finding(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    moved: dict[str, Any] = {}
    edit_surface(target, "sampler.yaml", lambda doc: moved.update({"3": doc.pop("3")}))
    (target / "surfaces" / "sampler.yaml").unlink()
    edit_surface(target, "misc.yaml", lambda doc: doc.update(moved))

    assert check_target(target) == ()


def test_a_changed_surface_value_is_not_a_finding(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"cfg": 99, "steps": 1}))

    assert check_target(target) == ()


def test_an_unreadable_surface_file_is_one_error_and_skips_the_surface_comparison(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    (target / "surfaces" / "sampler.yaml").write_text("'3': [unterminated\n")

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "file_unreadable"
    assert finding.target == target_of(file="surfaces/sampler.yaml")


def test_a_surface_file_that_is_not_a_mapping_of_mappings_is_unreadable(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "surfaces" / "misc.yaml").write_text("'5': just text\n")

    finding = sole(check_target(target))

    assert finding.rule == "file_unreadable"
    assert finding.target == target_of(file="surfaces/misc.yaml")


@pytest.mark.parametrize("damage", ["missing", "not json", "not an object"])
def test_an_unreadable_template_skips_the_template_checks_but_not_the_others(
    tmp_path: Path, damage: str
) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, style_guide=LONG_TEXT)
    set_policy(target, frozen=[{"node_id": "99", "key": "seed"}])
    template = target / "template.json"
    if damage == "missing":
        template.unlink()
    else:
        template.write_text("{broken" if damage == "not json" else "[]")

    findings = check_target(target)

    assert rules(findings) == ["extra_context_long_prose", "file_unreadable"]
    assert [f.target for f in findings if f.rule == "file_unreadable"] == [
        target_of(file="template.json")
    ]


def test_a_freeze_naming_a_node_the_template_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "99", "key": "seed"}])

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "freeze_node_unknown"
    assert finding.target == target_of(file="clo/policy.yaml", node_id="99", key="seed")
    assert "99" in finding.message


def test_a_freeze_naming_a_key_the_node_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "3", "key": "nope"}])

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "freeze_key_unknown"
    assert finding.target == target_of(file="clo/policy.yaml", node_id="3", key="nope")
    assert "nope" in finding.message


def test_a_pin_naming_a_node_the_template_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "99", "key": "seed", "value": 1}])

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "pin_node_unknown"
    assert finding.target == target_of(file="goal.yaml", node_id="99", key="seed")


def test_a_pin_naming_a_key_the_node_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": 3, "key": "nope", "value": 1}])

    finding = sole(check_target(target))

    assert finding.rule == "pin_key_unknown"
    assert finding.target == target_of(file="goal.yaml", node_id="3", key="nope")


def test_pins_and_freezes_that_name_real_node_and_key_pairs_are_not_reported(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_goal(
        target,
        pinned_inputs=[{"node_id": "3", "key": "seed", "value": 1},
                       {"node_id": "5", "key": "width", "value": 768}],
    )
    set_policy(target, frozen=[{"node_id": "3", "key": "cfg"}, {"node_id": "9", "key": "images"}])

    assert check_target(target) == ()


def test_editing_a_fresh_target_to_add_a_dangling_freeze_is_reported_on_rerun(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    assert check_target(target) == ()

    set_policy(target, frozen=[{"node_id": "3", "key": "seed"}, {"node_id": "12", "key": "cfg"}])

    finding = sole(check_target(target))
    assert finding.rule == "freeze_node_unknown"
    assert finding.target.node_id == "12"
