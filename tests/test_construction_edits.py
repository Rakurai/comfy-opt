"""Edits and choices the catalog cannot honor are flagged on the draft, never dropped quietly."""

from __future__ import annotations

from comfy_opt.construction import Choices, Draft, Operation, construct
from tests.support.construction import image_catalog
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
    assert [o.operation for o in draft.objections] == [""]
    assert mentions([draft.objections[0].message], "output")
