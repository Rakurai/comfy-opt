"""Edits and choices the catalog cannot honor are flagged on the draft, never dropped quietly."""

from __future__ import annotations

from comfy_opt.construction import (
    Choices,
    Draft,
    Edit,
    Insertion,
    Operation,
    Restructured,
    construct,
    restructure,
)
from comfy_opt.core.bindings import Bindings
from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec
from tests.support.construction import image_catalog
from tests.support.fakes import FakeCatalogSource
from tests.support.proposals import mentions

GRAIN = Operation("Grain", "LayerFilter: AddGrain", connections={"image": "Composition"})
RESULT = Operation("Result", "SaveImage", connections={"images": "Grain"})


def draft_of(*operations: Operation) -> Draft:
    return construct(Choices(roles=("Composition",), operations=operations), image_catalog())


def test_editing_an_operation_the_draft_lacks_is_objected_to_not_ignored() -> None:
    draft = draft_of(GRAIN, RESULT)

    edited = draft.with_value("Vignette", "grain_power", 0.4)

    assert [(o.operation, o.input) for o in edited.objections] == [("Vignette", "grain_power")]
    assert mentions([edited.objections[0].message], "Vignette")
    assert edited.graph == draft.graph


def test_a_value_does_not_replace_a_connection() -> None:
    draft = draft_of(GRAIN, RESULT)

    edited = draft.with_value("Grain", "image", 0.4)

    assert [(o.operation, o.input) for o in edited.objections] == [("Grain", "image")]
    source = [draft.node_id("Composition"), 0]
    assert edited.graph[draft.node_id("Grain")]["inputs"]["image"] == source


def test_editing_an_input_the_node_lacks_is_objected_to_and_leaves_the_graph() -> None:
    draft = draft_of(GRAIN, RESULT)

    edited = draft.with_value("Grain", "grain_colour", 1)

    assert [(o.operation, o.input) for o in edited.objections] == [("Grain", "grain_colour")]
    assert edited.graph == draft.graph


def test_a_scalar_edit_keeps_every_node_id() -> None:
    draft = draft_of(GRAIN, RESULT)

    assert draft.with_value("Grain", "grain_power", 0.4).ids == draft.ids


def test_a_draft_with_no_image_output_is_flagged() -> None:
    draft = draft_of(GRAIN)

    assert draft.inspection.outputs == ()
    assert [o.operation for o in draft.objections] == [None]
    assert mentions([draft.objections[0].message], "output")


def test_a_connection_back_to_its_own_operation_is_objected_to() -> None:
    looped = Operation("Grain", "LayerFilter: AddGrain", connections={"image": "Grain"})

    draft = draft_of(looped, RESULT)

    assert [(o.operation, o.input) for o in draft.objections] == [("Grain", "image")]
    assert mentions([draft.objections[0].message], "Grain")


def test_a_cycle_through_several_operations_objects_at_each_connection_in_it() -> None:
    first = Operation("First", "LayerFilter: AddGrain", connections={"image": "Second"})
    second = Operation("Second", "LayerFilter: AddGrain", connections={"image": "Third"})
    third = Operation("Third", "LayerFilter: AddGrain", connections={"image": "First"})
    result = Operation("Result", "SaveImage", connections={"images": "Third"})

    draft = draft_of(first, second, third, result)

    found = {(o.operation, o.input) for o in draft.objections}
    assert found == {("First", "image"), ("Second", "image"), ("Third", "image")}


def test_a_connection_to_a_later_operation_without_a_cycle_is_not_objected_to() -> None:
    early = Operation("Early", "LayerFilter: AddGrain", connections={"image": "Late"})
    late = Operation("Late", "LayerFilter: AddGrain", connections={"image": "Composition"})
    result = Operation("Result", "SaveImage", connections={"images": "Early"})

    assert draft_of(early, late, result).objections == ()


def test_a_value_of_the_wrong_numeric_type_is_objected_to() -> None:
    draft = draft_of(GRAIN, RESULT)

    edited = draft.with_value("Grain", "grain_power", "strong")

    assert [(o.operation, o.input) for o in edited.objections] == [("Grain", "grain_power")]
    assert mentions([edited.objections[0].message], "FLOAT")


def test_a_float_for_an_unbounded_int_is_objected_to() -> None:
    steps = NodeSpec(
        class_type="Steps",
        inputs=(InputSpec(name="count", kind="widget", type="INT", default=1),),
        outputs=("IMAGE",),
    )
    nodes = {**image_catalog().node_catalog({"LoadImage", "SaveImage"}).nodes, "Steps": steps}
    choices = Choices(("Composition",), (Operation("Steps", "Steps", values={"count": 2.5}),))

    draft = construct(choices, FakeCatalogSource(NodeCatalog(nodes=nodes)))

    assert [(o.operation, o.input) for o in draft.objections if o.operation] == [("Steps", "count")]
    assert mentions([draft.objections[0].message], "INT")


def test_a_value_cannot_clobber_the_connection_an_insertion_reads() -> None:
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "b.png"}},
        "3": {
            "class_type": "SaveImage",
            "inputs": {"images": ["1", 0], "filename_prefix": "ComfyUI"},
        },
    }
    catalog = image_catalog().node_catalog({"LoadImage", "SaveImage", "LayerColor: ColorBalance"})

    def tint_with(values: dict[str, object]) -> Restructured:
        tint = Insertion(
            node_id="4",
            class_type="LayerColor: ColorBalance",
            on=("3", "images"),
            input="image",
            values=values,
        )
        return restructure(
            graph,
            Edit(insertions=(tint,)),
            slots=(),
            bindings=Bindings(entries=()),
            catalog=catalog,
            scope={"3", "4"},
        )

    assert tint_with({"cyan_red": 0.2}).objections == ()

    refused = tint_with({"image": ["2", 0]})

    assert mentions(refused.objections, "image")
