"""Constructing a reviewable image workflow from explicit editor choices, offline.

The editor's choices name roles (each fed by its own image loader) and operations (a catalog node
type, which of its inputs connect to which role or operation, and chosen values). The output is
the operation of an image-output class, which `inspect_graph` reports as the draft's expected
output. The draft is the connected API workflow with named slots, effective controls and that
output, before any image exists. Graph facts are read from the API workflow itself with the
helpers in `tests/support/construction.py`, not through the module under test.
"""

from __future__ import annotations

import pytest
from comfy_opt.construction import (  # type: ignore[import-not-found,import-untyped,unused-ignore]  # lands with task 1
    Choices,
    Operation,
    construct,
)

from comfy_opt.core.assembler import wire_references
from comfy_opt.core.bindings import IMAGE_LOADER_CLASSES
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import InputSlot
from tests.support.construction import image_catalog, linked, loader_ids, unfilled, upstream
from tests.support.fakes import UnreachableSource
from tests.support.proposals import mentions

ROLES = ("Composition", "Palette", "Texture")


def three_role_choices(grain_power: float = 0.1) -> Choices:
    return Choices(
        roles=ROLES,
        operations=(
            Operation(
                "Palette transfer",
                "ColorMatch",
                connections={"image_ref": "Palette", "image_target": "Composition"},
                values={"method": "reinhard"},
            ),
            Operation(
                "Texture blend",
                "ImageBlend",
                connections={"image1": "Palette transfer", "image2": "Texture"},
                values={"blend_factor": 0.15, "blend_mode": "soft_light"},
            ),
            Operation(
                "Grain",
                "LayerFilter: AddGrain",
                connections={"image": "Texture blend"},
                values={"grain_power": grain_power},
            ),
            Operation("Result", "SaveImage", connections={"images": "Grain"}),
        ),
    )


def two_operations(
    *, source: str = "Composition", effect: Operation | None = None
) -> tuple[Operation, ...]:
    return (
        effect
        or Operation("Grain", "LayerFilter: AddGrain", connections={"image": source}),
        Operation("Result", "SaveImage", connections={"images": "Grain"}),
    )


def test_each_role_feeds_its_own_loader_and_the_chosen_connections_are_in_the_graph() -> None:
    draft = construct(three_role_choices(), image_catalog())

    assert draft.objections == ()
    graph = draft.graph
    assert all(isinstance(slot, InputSlot) for slot in draft.slots)
    assert {slot.name for slot in draft.slots} == set(ROLES)
    slot_nodes = [slot.node_id for slot in draft.slots]
    assert len(set(slot_nodes)) == 3
    assert set(slot_nodes) == loader_ids(graph)
    assert all(graph[i]["class_type"] in IMAGE_LOADER_CLASSES for i in slot_nodes)
    by_role = {slot.name: slot.node_id for slot in draft.slots}
    match, blend = draft.node_id("Palette transfer"), draft.node_id("Texture blend")
    grain, result = draft.node_id("Grain"), draft.node_id("Result")
    assert graph[match]["inputs"]["image_ref"] == [by_role["Palette"], 0]
    assert graph[match]["inputs"]["image_target"] == [by_role["Composition"], 0]
    assert graph[blend]["inputs"]["image1"] == [match, 0]
    assert graph[blend]["inputs"]["image2"] == [by_role["Texture"], 0]
    assert graph[grain]["inputs"]["image"] == [blend, 0]
    assert graph[result]["inputs"]["images"] == [grain, 0]
    assert upstream(graph, result) == {match, blend, grain, *slot_nodes}


def test_every_input_traces_through_the_graph_to_the_output() -> None:
    draft = construct(three_role_choices(), image_catalog())
    result = draft.node_id("Result")

    assert draft.inspection.outputs == (result,)
    for slot in draft.slots:
        path = draft.trace(slot.name)
        assert path[0] == slot.node_id
        assert path[-1] == result
        assert all(linked(draft.graph, a, b) for a, b in zip(path, path[1:], strict=False))
    assert draft.node_id("Palette transfer") in draft.trace("Composition")
    assert draft.node_id("Palette transfer") not in draft.trace("Texture")
    assert draft.node_id("Grain") in draft.trace("Texture")


def test_an_input_that_reaches_no_output_has_no_trace() -> None:
    choices = Choices(roles=("Composition", "Spare"), operations=two_operations())
    draft = construct(choices, image_catalog())

    assert draft.trace("Spare") == ()
    assert draft.trace("Composition")[-1] == draft.node_id("Result")


def test_an_output_with_nothing_connected_is_asked_about_and_traces_nothing() -> None:
    choices = Choices(
        roles=("Composition",),
        operations=(
            Operation("Grain", "LayerFilter: AddGrain", connections={"image": "Composition"}),
            Operation("Result", "SaveImage"),
        ),
    )
    draft = construct(choices, image_catalog())

    assert draft.objections == ()
    assert ("Result", "images") in {(item.operation, item.input) for item in draft.unresolved}
    assert draft.trace("Composition") == ()


def test_the_draft_is_complete_for_execution_once_images_are_bound() -> None:
    draft = construct(three_role_choices(), image_catalog())

    bound = wire_references(draft.graph, {slot.node_id: f"{slot.name}.png" for slot in draft.slots})

    assert draft.objections == ()
    assert draft.unresolved == ()
    assert unfilled(bound) == []
    assert all(bound[slot.node_id]["inputs"]["image"] == f"{slot.name}.png" for slot in draft.slots)
    assert bound[draft.node_id("Result")]["inputs"]["filename_prefix"]


def test_controls_show_their_effective_values_and_catalog_facts() -> None:
    draft = construct(three_role_choices(), image_catalog())
    grain = draft.inspection.node(draft.node_id("Grain"))

    power, scale = grain.control("grain_power"), grain.control("grain_scale")
    assert power.value == 0.1
    assert (power.minimum, power.maximum) == (0, 1)
    assert scale.value == 1 and scale.default == 1
    assert draft.graph[draft.node_id("Grain")]["inputs"]["grain_scale"] == 1
    blend = draft.inspection.node(draft.node_id("Texture blend"))
    assert blend.control("blend_mode").choices is not None
    assert {(link.name, link.type) for link in blend.links} == {
        ("image1", "IMAGE"),
        ("image2", "IMAGE"),
    }


def test_missing_images_leave_the_draft_reviewable() -> None:
    draft = construct(three_role_choices(), image_catalog())

    assert draft.objections == ()
    assert draft.unresolved == ()
    missing = {b.slot: b.node_id for b in draft.blockers if b.kind == "missing_image"}
    assert missing == {slot.name: slot.node_id for slot in draft.slots}
    assert draft.graph


def test_an_unchosen_required_value_or_connection_is_asked_about() -> None:
    choices = Choices(
        roles=("Composition",),
        operations=(
            Operation("Texture blend", "ImageBlend", connections={"image1": "Composition"}),
            Operation("Result", "SaveImage", connections={"images": "Texture blend"}),
        ),
    )
    draft = construct(choices, image_catalog())

    assert draft.objections == ()
    assert draft.graph
    asked = {(item.operation, item.input) for item in draft.unresolved}
    assert asked == {("Texture blend", "image2"), ("Texture blend", "blend_mode")}


def test_editing_the_grain_control_changes_the_graph_that_renders() -> None:
    draft = construct(three_role_choices(0.1), image_catalog())
    grain = draft.node_id("Grain")

    edited = draft.with_value("Grain", "grain_power", 0.4)

    assert edited.objections == ()
    assert edited.graph[grain]["inputs"]["grain_power"] == 0.4
    assert edited.inspection.node(grain).control("grain_power").value == 0.4
    assert draft.graph[grain]["inputs"]["grain_power"] == 0.1
    others = {i: n for i, n in edited.graph.items() if i != grain}
    assert others == {i: n for i, n in draft.graph.items() if i != grain}
    assert edited.slots == draft.slots


def test_an_edit_outside_the_catalog_bounds_is_objected_to() -> None:
    draft = construct(three_role_choices(), image_catalog())

    edited = draft.with_value("Grain", "grain_power", 5.0)

    assert [(o.operation, o.input) for o in edited.objections] == [("Grain", "grain_power")]
    assert mentions([edited.objections[0].message], "grain_power")
    assert draft.objections == ()


def test_a_value_outside_a_combo_choice_is_objected_to() -> None:
    operations = (
        Operation(
            "Palette transfer",
            "ColorMatch",
            connections={"image_ref": "Palette", "image_target": "Composition"},
            values={"method": "no-such-method"},
        ),
        Operation("Result", "SaveImage", connections={"images": "Palette transfer"}),
    )
    draft = construct(
        Choices(roles=("Composition", "Palette"), operations=operations), image_catalog()
    )

    assert [(o.operation, o.input) for o in draft.objections] == [("Palette transfer", "method")]


def test_an_operation_the_catalog_lacks_is_named_in_the_objection() -> None:
    draft = construct(three_role_choices(), image_catalog(without=("ImageBlend",)))

    found = [o for o in draft.objections if o.operation == "Texture blend"]
    assert mentions([o.message for o in found], "ImageBlend")


def test_a_connection_of_the_wrong_type_is_objected_to_at_its_input() -> None:
    operations = (
        Operation("Mask", "ImageToMask", connections={"image": "Composition"}),
        Operation("Grain", "LayerFilter: AddGrain", connections={"image": "Mask"}),
        Operation("Result", "SaveImage", connections={"images": "Grain"}),
    )
    draft = construct(Choices(roles=("Composition",), operations=operations), image_catalog())

    assert [(o.operation, o.input) for o in draft.objections] == [("Grain", "image")]
    assert mentions([draft.objections[0].message], "IMAGE", "MASK")


def test_a_connection_to_an_input_the_node_does_not_have_is_objected_to() -> None:
    draft = construct(
        Choices(
            roles=("Composition",),
            operations=two_operations(
                effect=Operation(
                    "Grain", "LayerFilter: AddGrain", connections={"picture": "Composition"}
                )
            ),
        ),
        image_catalog(),
    )

    assert [(o.operation, o.input) for o in draft.objections] == [("Grain", "picture")]


def test_different_roles_nodes_and_catalogs_build_a_different_draft() -> None:
    operations = (
        Operation(
            "Match",
            "ColorMatch",
            connections={"image_ref": "Mood", "image_target": "Subject"},
        ),
        Operation(
            "Tint",
            "LayerColor: ColorBalance",
            connections={"image": "Match"},
            values={"cyan_red": 0.05},
        ),
        Operation("Out", "SaveImage", connections={"images": "Tint"}),
    )
    draft = construct(
        Choices(roles=("Subject", "Mood"), operations=operations),
        image_catalog(without=("ImageBlend", "LayerFilter: AddGrain")),
    )

    assert draft.objections == ()
    assert {slot.name for slot in draft.slots} == {"Subject", "Mood"}
    assert {n["class_type"] for n in draft.graph.values()} == {
        "LoadImage",
        "ColorMatch",
        "LayerColor: ColorBalance",
        "SaveImage",
    }
    assert len(loader_ids(draft.graph)) == 2
    assert draft.inspection.outputs == (draft.node_id("Out"),)
    assert draft.trace("Mood")[-1] == draft.node_id("Out")
    assert draft.inspection.node(draft.node_id("Tint")).control("cyan_red").value == 0.05


def test_a_catalog_that_cannot_answer_is_an_error_not_an_empty_draft() -> None:
    unreachable = UnreachableSource(ComfyOptError("comfy_unreachable", "ComfyUI is down", {}))

    with pytest.raises(ComfyOptError):
        construct(three_role_choices(), unreachable)
