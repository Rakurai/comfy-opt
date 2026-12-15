"""R3: a bound reference image is planned for upload; a missing file fails before submission."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.references import plan_references
from tests.support.checks import (
    add_image_loader,
    declare_slots,
    fresh_target,
    place_image,
    write_bindings,
)

pytestmark = pytest.mark.usefixtures("isolated_git")

PURPOSE = "PRIVATE-PURPOSE-4c1e"


def test_a_target_with_no_slots_plans_nothing(tmp_path: Path) -> None:
    assert plan_references(fresh_target(tmp_path)) == ()


def test_a_bound_slot_plans_its_file_node_and_content_hash(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/ref.png", PURPOSE))
    place_image(target, "input/ref.png")

    [plan] = plan_references(target)

    assert (plan.slot, plan.node_id, plan.image) == ("reference", "10", "input/ref.png")
    assert plan.path == target / "input" / "ref.png"
    assert plan.sha256 == hashlib.sha256((target / "input" / "ref.png").read_bytes()).hexdigest()


def test_plans_follow_slot_declaration_order_and_skip_unbound_slots(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    add_image_loader(target, "11")
    add_image_loader(target, "12")
    declare_slots(target, ("b", "11"), ("a", "10"), ("c", "12"))
    write_bindings(target, ("a", "input/a.png", "p"), ("b", "input/b.png", "p"))
    place_image(target, "input/a.png")
    place_image(target, "input/b.png")

    assert [p.slot for p in plan_references(target)] == ["b", "a"]


def test_a_bound_file_that_is_missing_fails_naming_slot_and_path_only(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    declare_slots(target, ("reference", "10"))
    write_bindings(target, ("reference", "input/gone.png", PURPOSE))

    with pytest.raises(ComfyOptError) as raised:
        plan_references(target)

    assert raised.value.code == "invalid_bindings"
    assert "reference" in raised.value.message
    assert "input/gone.png" in raised.value.message
    assert PURPOSE not in raised.value.message + str(raised.value.details)


def test_a_binding_for_an_undeclared_slot_fails(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_bindings(target, ("ghost", "input/a.png", "p"))
    place_image(target, "input/a.png")

    with pytest.raises(ComfyOptError) as raised:
        plan_references(target)

    assert raised.value.code == "invalid_bindings"
    assert "ghost" in raised.value.message
