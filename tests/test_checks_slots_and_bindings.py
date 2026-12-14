"""R1, R3 and R4: slot and binding findings, reported in the findings' shape."""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.checks import check_bindings, check_target
from comfy_opt.core.goal import InputSlot
from comfy_opt.core.goal_files import load_goal
from tests.support.checks import (
    add_image_loader,
    add_node,
    declare_slots,
    fresh_target,
    place_image,
    rules,
    sole,
    target_of,
    write_bindings,
    write_goal,
    write_yaml,
)

pytestmark = pytest.mark.usefixtures("isolated_git")

PURPOSE = "PURPOSE-SECRET-91bc"
REFERENCE = InputSlot(name="reference", node_id="10")


def bound_target(tmp_path: Path) -> Path:
    """A target whose slot `reference` is tied to loader node 10 and bound to an image on disk."""
    target = fresh_target(tmp_path)
    add_image_loader(target)
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/ref.png", PURPOSE))
    place_image(target)
    return target


def test_a_slot_tied_to_a_loader_bound_to_an_existing_image_has_no_findings(
    tmp_path: Path,
) -> None:
    target = bound_target(tmp_path)

    assert check_target(target) == ()
    assert check_bindings(target, load_goal(target).goal.input_slots) == ()


def test_the_mask_loader_is_an_image_loader_too(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, class_type="LoadImageMask")
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/ref.png", PURPOSE))
    place_image(target)

    assert check_target(target) == ()


def test_a_target_with_no_slots_and_no_bindings_file_has_no_findings(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "bindings.yaml").unlink(missing_ok=True)

    assert check_target(target) == ()
    assert check_bindings(target, ()) == ()


def test_a_slot_with_no_binding_is_an_error_naming_the_slot(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    write_bindings(target)

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "slot_unbound"
    assert finding.target == target_of(file="goal.yaml", node_id="10")
    assert "reference" in finding.message


def test_a_declared_slot_with_no_bindings_file_is_unbound(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    (target / "bindings.yaml").unlink()

    finding = sole(check_target(target))

    assert finding.rule == "slot_unbound"
    assert "reference" in finding.message


def test_a_binding_for_an_undeclared_slot_is_an_error_naming_the_slot(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    write_bindings(
        target,
        ("reference", "input/ref.png", PURPOSE),
        ("style", "input/ref.png", PURPOSE),
    )

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "binding_slot_unknown"
    assert finding.target == target_of(file="bindings.yaml")
    assert "style" in finding.message
    assert "reference" not in finding.message


def test_a_binding_in_a_target_that_declares_no_slots_is_for_an_undeclared_slot(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_bindings(target, ("reference", "input/ref.png", PURPOSE))
    place_image(target)

    finding = sole(check_target(target))

    assert finding.rule == "binding_slot_unknown"
    assert "reference" in finding.message


def test_a_bound_image_that_does_not_exist_is_an_error_naming_the_path(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    (target / "input" / "ref.png").unlink()

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "binding_image_missing"
    assert finding.target == target_of(file="input/ref.png")
    assert "input/ref.png" in finding.message
    assert "reference" in finding.message


def test_a_missing_image_for_an_undeclared_slot_is_reported_for_both_faults(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_bindings(target, ("style", "input/gone.png", PURPOSE))

    assert rules(check_target(target)) == ["binding_image_missing", "binding_slot_unknown"]


def test_each_fault_is_its_own_finding(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target)
    declare_slots(target, ("reference", "10"), ("detail", "10"))
    write_bindings(
        target,
        ("reference", "input/gone.png", PURPOSE),
        ("style", "input/ref.png", PURPOSE),
    )
    place_image(target)

    findings = check_target(target)

    assert rules(findings) == ["binding_image_missing", "binding_slot_unknown", "slot_unbound"]
    assert {f.rule: f.message for f in findings}["slot_unbound"].count("detail") == 1


def test_a_slot_naming_a_node_the_template_lacks_is_an_error_naming_the_slot(
    tmp_path: Path,
) -> None:
    target = bound_target(tmp_path)
    declare_slots(target, ("reference", "99"))

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "slot_node_unknown"
    assert finding.target == target_of(file="goal.yaml", node_id="99")
    assert "reference" in finding.message


@pytest.mark.parametrize("node_id", ["3", "9"], ids=["sampler", "image saver"])
def test_a_slot_tied_to_a_node_that_is_not_an_image_loader_is_an_error(
    tmp_path: Path, node_id: str
) -> None:
    target = bound_target(tmp_path)
    declare_slots(target, ("reference", node_id))

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "slot_node_not_image_loader"
    assert finding.target == target_of(file="goal.yaml", node_id=node_id)
    assert "reference" in finding.message


def test_a_node_without_a_class_type_is_not_an_image_loader(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_node(target, "10", "LoadImage", {"image": "example.png"})
    template = target / "template.json"
    template.write_text(template.read_text().replace('"class_type": "LoadImage"', '"kind": "x"'))
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/ref.png", PURPOSE))
    place_image(target)

    finding = sole(check_target(target))

    assert finding.rule == "slot_node_not_image_loader"


def test_each_slot_is_judged_on_its_own(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    declare_slots(target, ("reference", "10"), ("style", "99"), ("detail", "3"))
    write_bindings(
        target,
        ("reference", "input/ref.png", PURPOSE),
        ("style", "input/ref.png", PURPOSE),
        ("detail", "input/ref.png", PURPOSE),
    )

    findings = check_target(target)

    assert rules(findings) == ["slot_node_not_image_loader", "slot_node_unknown"]
    assert any("style" in f.message for f in findings if f.rule == "slot_node_unknown")
    assert any("detail" in f.message for f in findings if f.rule == "slot_node_not_image_loader")


def test_a_template_that_does_not_load_does_not_hide_a_missing_binding(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    (target / "template.json").unlink()
    write_bindings(target)

    assert rules(check_target(target)) == ["file_unreadable", "slot_unbound"]


def test_a_goal_that_does_not_load_skips_every_slot_and_binding_check(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    (target / "goal.yaml").unlink()
    write_bindings(target, ("style", "input/gone.png", PURPOSE))

    assert rules(check_target(target)) == ["goal_invalid"]


def test_a_bindings_file_that_does_not_load_is_one_error_that_skips_the_comparison(
    tmp_path: Path,
) -> None:
    target = bound_target(tmp_path)
    write_yaml(
        target / "bindings.yaml",
        {"bindings": [{"slot": "reference", "image": "elsewhere/ref.png", "purpose": PURPOSE}]},
    )

    finding = sole(check_target(target))

    assert finding.severity == "error"
    assert finding.rule == "bindings_invalid"
    assert finding.target == target_of(file="bindings.yaml")
    assert "#0" in finding.message


def test_a_bindings_file_that_is_not_yaml_is_a_bindings_error(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    (target / "bindings.yaml").write_text("bindings: [unterminated\n")

    assert rules(check_target(target)) == ["bindings_invalid"]


def test_a_bad_bindings_file_does_not_hide_a_slot_that_names_no_node(tmp_path: Path) -> None:
    target = bound_target(tmp_path)
    declare_slots(target, ("reference", "99"))
    (target / "bindings.yaml").write_text("bindings: [unterminated\n")

    assert rules(check_target(target)) == ["bindings_invalid", "slot_node_unknown"]


def test_a_stray_bindings_file_in_a_target_without_slots_is_judged_on_its_content(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_bindings(target)

    assert check_target(target) == ()


def test_slot_and_binding_findings_never_carry_a_purpose(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target)
    declare_slots(target, ("reference", "99"), ("detail", "10"))
    write_bindings(
        target,
        ("style", "input/gone.png", PURPOSE),
        ("reference", "input/gone.png", PURPOSE),
    )

    findings = check_target(target)

    assert len(findings) >= 4
    assert PURPOSE not in "".join(f.model_dump_json() for f in findings)


def test_slots_declared_beside_other_goal_content_add_no_extra_context_warning(
    tmp_path: Path,
) -> None:
    target = bound_target(tmp_path)
    write_goal(
        target,
        input_slots=[{"name": "reference", "node_id": "10"}],
        pinned_inputs=[{"node_id": "3", "key": "seed", "value": 7}],
    )

    assert check_target(target) == ()


def test_checking_bindings_directly_reports_against_the_given_slots(tmp_path: Path) -> None:
    target = bound_target(tmp_path)

    findings = check_bindings(target, (REFERENCE, InputSlot(name="detail", node_id="10")))

    assert rules(findings) == ["slot_unbound"]
    assert "detail" in sole(findings).message
