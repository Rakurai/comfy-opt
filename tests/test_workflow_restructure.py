"""Restructuring an existing version in memory: insert an operation, remove an image input.

The base is a hand-written API graph with its input slots and bindings, as a stored version holds
them. The expected graphs, differences and objections are specified here from the graph's own
connections, not read back through the module under test. Node ids are chosen to be distinctive,
and a node the change does not touch must come out exactly as it went in.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from comfy_opt.construction import (  # type: ignore[attr-defined]  # entry point lands with #176
    Edit,
    Insertion,
    Removal,
    restructure,
)
from comfy_opt.core.bindings import Binding, Bindings
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.goal import InputSlot, PinnedInput
from comfy_opt.core.workflow_format import ApiWorkflow
from tests.support.construction import NODES, image_catalog, upstream
from tests.support.proposals import mentions

COMPOSITION, PALETTE, TEXTURE = "101", "102", "103"
MATCH, BLEND, GRAIN, SAVE, TINT = "104", "105", "106", "107", "108"

SLOTS = (
    InputSlot(name="Composition", node_id=COMPOSITION),
    InputSlot(name="Palette", node_id=PALETTE),
    InputSlot(name="Texture", node_id=TEXTURE),
)
BINDINGS = Bindings(
    entries=(
        Binding(slot="Composition", image="input/composition.png", purpose="the scene to keep"),
        Binding(slot="Palette", image="input/palette.png", purpose="the colours to borrow"),
        Binding(slot="Texture", image="input/texture.png", purpose="the surface to add"),
    )
)
CATALOG: NodeCatalog = image_catalog().node_catalog({n.class_type for n in NODES})


def _loader(image: str) -> dict[str, Any]:
    return {"class_type": "LoadImage", "inputs": {"image": image}}


def three_image() -> ApiWorkflow:
    """Composition and Palette matched, Texture blended in, then grain. Settings are deliberately
    not the catalog's defaults."""
    return {
        COMPOSITION: _loader("input/composition.png"),
        PALETTE: _loader("input/palette.png"),
        TEXTURE: _loader("input/texture.png"),
        MATCH: {
            "class_type": "ColorMatch",
            "inputs": {
                "image_ref": [PALETTE, 0],
                "image_target": [COMPOSITION, 0],
                "method": "reinhard",
                "strength": 2.5,
            },
        },
        BLEND: {
            "class_type": "ImageBlend",
            "inputs": {
                "image1": [MATCH, 0],
                "image2": [TEXTURE, 0],
                "blend_factor": 0.15,
                "blend_mode": "soft_light",
            },
        },
        GRAIN: {
            "class_type": "LayerFilter: AddGrain",
            "inputs": {
                "image": [BLEND, 0],
                "grain_power": 0.37,
                "grain_scale": 1,
                "grain_sat": 1,
            },
        },
        SAVE: {
            "class_type": "SaveImage",
            "inputs": {"images": [GRAIN, 0], "filename_prefix": "ComfyUI"},
        },
    }


def tinted() -> ApiWorkflow:
    graph = three_image()
    graph[TINT] = {
        "class_type": "LayerColor: ColorBalance",
        "inputs": {
            "image": [GRAIN, 0],
            "cyan_red": 0.05,
            "magenta_green": 0,
            "yellow_blue": 0,
        },
    }
    graph[SAVE]["inputs"]["images"] = [TINT, 0]
    return graph


TINT_AT_SAVE = Edit(
    insertions=(
        Insertion(
            node_id=TINT,
            class_type="LayerColor: ColorBalance",
            on=(SAVE, "images"),
            input="image",
            values={"cyan_red": 0.05},
        ),
    )
)
DROP_TEXTURE = Edit(removals=(Removal(slot="Texture", bypass={BLEND: "image1"}),))
TINT_SCOPE = {SAVE, TINT}
DROP_SCOPE = {TEXTURE, BLEND, GRAIN}


def run(
    graph: ApiWorkflow,
    edit: Edit,
    *,
    scope: set[str],
    slots: tuple[InputSlot, ...] = SLOTS,
    bindings: Bindings = BINDINGS,
    catalog: NodeCatalog = CATALOG,
    pins: tuple[PinnedInput, ...] = (),
    frozen: frozenset[tuple[str, str]] = frozenset(),
) -> Any:
    return restructure(
        graph,
        edit,
        slots=slots,
        bindings=bindings,
        catalog=catalog,
        scope=scope,
        pins=pins,
        frozen=frozen,
    )


def node_changes(result: Any) -> set[tuple[str, str]]:
    return {(c.node_id, c.kind) for c in result.difference.nodes}


def control_changes(result: Any) -> set[tuple[str, str, str]]:
    return {(c.node_id, c.key, c.kind) for c in result.difference.controls}


def link_changes(result: Any) -> set[tuple[str, str, str]]:
    return {(c.node_id, c.key, c.kind) for c in result.difference.links}


def untouched(graph: ApiWorkflow, base: ApiWorkflow, *ids: str) -> bool:
    """Whether every node of `base` but `ids` is in `graph` exactly as it was."""
    return all(graph.get(i) == node for i, node in base.items() if i not in ids)


# R3a: insert a tint


def test_a_tint_is_inserted_on_the_chosen_connection_and_everything_else_is_untouched() -> None:
    base = three_image()

    result = run(base, TINT_AT_SAVE, scope=TINT_SCOPE)

    assert result.objections == ()
    graph = result.graph
    assert graph[TINT] == tinted()[TINT]
    assert graph[SAVE]["inputs"] == tinted()[SAVE]["inputs"]
    assert untouched(graph, base, SAVE)
    assert set(graph) == {*base, TINT}
    assert result.slots == SLOTS
    assert result.bindings == BINDINGS


def test_the_difference_of_a_tint_is_exactly_the_new_node_and_the_rewired_connection() -> None:
    result = run(three_image(), TINT_AT_SAVE, scope=TINT_SCOPE)

    assert node_changes(result) == {(TINT, "added")}
    assert link_changes(result) == {(SAVE, "images", "changed"), (TINT, "image", "added")}
    assert control_changes(result) == {
        (TINT, "cyan_red", "added"),
        (TINT, "magenta_green", "added"),
        (TINT, "yellow_blue", "added"),
    }
    rewired = next(c for c in result.difference.links if c.node_id == SAVE)
    assert (rewired.before.source_node, rewired.after.source_node) == (GRAIN, TINT)
    kept = {(e.node_id, e.key, e.source_node) for e in result.difference.preserved_links}
    assert (BLEND, "image1", MATCH) in kept
    assert (GRAIN, "image", BLEND) in kept


@pytest.mark.parametrize(
    ("on", "source"),
    [((SAVE, "images"), GRAIN), ((GRAIN, "image"), BLEND), ((MATCH, "image_ref"), PALETTE)],
)
def test_a_tint_goes_wherever_it_is_inserted_and_reads_what_that_connection_read(
    on: tuple[str, str], source: str
) -> None:
    base = three_image()
    edit = Edit(
        insertions=(
            Insertion(
                node_id=TINT,
                class_type="LayerColor: ColorBalance",
                on=on,
                input="image",
                values={"cyan_red": 0.05},
            ),
        )
    )

    result = run(base, edit, scope={on[0], TINT})

    assert result.objections == ()
    assert result.graph[TINT]["inputs"]["image"] == [source, 0]
    assert result.graph[on[0]]["inputs"][on[1]] == [TINT, 0]
    assert untouched(result.graph, base, on[0])
    assert node_changes(result) == {(TINT, "added")}


def test_an_empty_edit_changes_nothing() -> None:
    base = three_image()

    result = run(base, Edit(), scope=set())

    assert result.objections == ()
    assert result.graph == base
    assert (result.difference.nodes, result.difference.controls, result.difference.links) == (
        (),
        (),
        (),
    )


def test_the_supplied_version_is_never_edited() -> None:
    base = tinted()
    before = copy.deepcopy(base)

    run(base, DROP_TEXTURE, scope=DROP_SCOPE)
    run(base, DROP_TEXTURE, scope=set())

    assert base == before


# R3b: remove an image input


def test_removing_texture_takes_its_loader_and_exclusive_operation_and_reconnects() -> None:
    base = tinted()

    result = run(base, DROP_TEXTURE, scope=DROP_SCOPE)

    assert result.objections == ()
    graph = result.graph
    assert set(graph) == set(base) - {TEXTURE, BLEND}
    assert graph[GRAIN]["inputs"] == {**base[GRAIN]["inputs"], "image": [MATCH, 0]}
    assert untouched(graph, base, TEXTURE, BLEND, GRAIN)
    reached = upstream(graph, SAVE)
    assert {COMPOSITION, PALETTE, MATCH, GRAIN, TINT} <= reached
    assert TEXTURE not in reached


def test_removing_texture_drops_its_slot_and_binding_and_keeps_the_others_as_they_were() -> None:
    result = run(tinted(), DROP_TEXTURE, scope=DROP_SCOPE)

    assert result.slots == SLOTS[:2]
    assert result.bindings == Bindings(entries=BINDINGS.entries[:2])


def test_the_difference_of_removing_texture_is_exactly_what_went_away_and_was_rewired() -> None:
    result = run(tinted(), DROP_TEXTURE, scope=DROP_SCOPE)

    assert node_changes(result) == {(TEXTURE, "removed"), (BLEND, "removed")}
    assert control_changes(result) == {
        (TEXTURE, "image", "removed"),
        (BLEND, "blend_factor", "removed"),
        (BLEND, "blend_mode", "removed"),
    }
    assert link_changes(result) == {
        (BLEND, "image1", "removed"),
        (BLEND, "image2", "removed"),
        (GRAIN, "image", "changed"),
    }
    kept = {(e.node_id, e.key) for e in result.difference.preserved_links}
    assert {(MATCH, "image_ref"), (MATCH, "image_target")} <= kept
    assert {(TINT, "image"), (SAVE, "images")} <= kept


def test_removing_the_input_on_the_other_side_of_a_blend_reconnects_the_other_input() -> None:
    base = three_image()
    base[BLEND]["inputs"].update({"image1": [TEXTURE, 0], "image2": [MATCH, 0]})
    edit = Edit(removals=(Removal(slot="Texture", bypass={BLEND: "image2"}),))

    result = run(base, edit, scope=DROP_SCOPE)

    assert result.objections == ()
    assert result.graph[GRAIN]["inputs"]["image"] == [MATCH, 0]
    assert BLEND not in result.graph


def test_a_different_topology_roles_and_catalog_remove_an_input_the_same_way() -> None:
    subject, mood, detail, match, blend, out = "401", "402", "403", "501", "502", "503"
    base: ApiWorkflow = {
        subject: _loader("input/subject.png"),
        mood: _loader("input/mood.png"),
        detail: _loader("input/detail.png"),
        match: {
            "class_type": "ColorMatch",
            "inputs": {
                "image_ref": [mood, 0],
                "image_target": [subject, 0],
                "method": "mkl",
                "strength": 1,
            },
        },
        blend: {
            "class_type": "ImageBlend",
            "inputs": {
                "image1": [detail, 0],
                "image2": [match, 0],
                "blend_factor": 0.3,
                "blend_mode": "overlay",
            },
        },
        out: {"class_type": "SaveImage", "inputs": {"images": [blend, 0], "filename_prefix": "x"}},
    }
    slots = (
        InputSlot(name="Subject", node_id=subject),
        InputSlot(name="Mood", node_id=mood),
        InputSlot(name="Detail", node_id=detail),
    )
    bindings = Bindings(
        entries=tuple(
            Binding(slot=s.name, image=f"input/{s.name.lower()}.png", purpose=s.name)
            for s in slots
        )
    )
    catalog = image_catalog(without=("LayerFilter: AddGrain",)).node_catalog(
        {n.class_type for n in NODES}
    )
    edit = Edit(removals=(Removal(slot="Detail", bypass={blend: "image2"}),))

    result = run(
        base, edit, scope={detail, blend, out}, slots=slots, bindings=bindings, catalog=catalog
    )

    assert result.objections == ()
    assert set(result.graph) == {subject, mood, match, out}
    assert result.graph[out]["inputs"]["images"] == [match, 0]
    assert untouched(result.graph, base, detail, blend, out)
    assert [s.name for s in result.slots] == ["Subject", "Mood"]
    assert [b.slot for b in result.bindings.entries] == ["Subject", "Mood"]
    assert node_changes(result) == {(detail, "removed"), (blend, "removed")}


def test_an_insertion_and_a_removal_in_one_edit_leave_a_graph_both_describe() -> None:
    edit = Edit(insertions=TINT_AT_SAVE.insertions, removals=DROP_TEXTURE.removals)

    result = run(three_image(), edit, scope=DROP_SCOPE | TINT_SCOPE)

    assert result.objections == ()
    graph = result.graph
    assert graph[SAVE]["inputs"]["images"] == [TINT, 0]
    assert graph[TINT]["inputs"]["image"] == [GRAIN, 0]
    assert graph[GRAIN]["inputs"]["image"] == [MATCH, 0]
    assert {TEXTURE, BLEND}.isdisjoint(graph)


# R3c: reject what the grant, the catalog or a protection does not allow


def test_a_structural_change_with_no_grant_is_rejected() -> None:
    assert run(three_image(), TINT_AT_SAVE, scope=set()).objections
    assert run(tinted(), DROP_TEXTURE, scope=set()).objections


@pytest.mark.parametrize("outside", [SAVE, TINT])
def test_an_insertion_is_rejected_unless_the_new_node_and_the_rewired_one_are_granted(
    outside: str,
) -> None:
    result = run(three_image(), TINT_AT_SAVE, scope=TINT_SCOPE - {outside})

    assert mentions(result.objections, outside)


@pytest.mark.parametrize("outside", [TEXTURE, BLEND, GRAIN])
def test_a_removal_is_rejected_unless_every_node_it_removes_or_rewires_is_granted(
    outside: str,
) -> None:
    result = run(tinted(), DROP_TEXTURE, scope=DROP_SCOPE - {outside})

    assert mentions(result.objections, outside)


def test_a_removal_that_leaves_a_connection_to_the_removed_loader_is_rejected() -> None:
    edit = Edit(removals=(Removal(slot="Texture"),))

    result = run(tinted(), edit, scope=DROP_SCOPE)

    assert mentions(result.objections, BLEND)


def test_removing_a_slot_the_version_does_not_have_is_rejected() -> None:
    edit = Edit(removals=(Removal(slot="Mask"),))

    result = run(tinted(), edit, scope=DROP_SCOPE)

    assert mentions(result.objections, "Mask")


@pytest.mark.parametrize(
    "removal",
    [
        Removal(slot="Texture", bypass={"999": "image1"}),
        Removal(slot="Texture", bypass={BLEND: "image3"}),
        Removal(slot="Texture", bypass={BLEND: "blend_factor"}),
    ],
    ids=["no such node", "no such input", "not a connection"],
)
def test_a_bypass_that_names_no_connection_to_continue_through_is_rejected(
    removal: Any,
) -> None:
    result = run(tinted(), Edit(removals=(removal,)), scope=DROP_SCOPE | {"999"})

    assert result.objections


def test_an_insertion_on_a_connection_the_version_does_not_have_is_rejected() -> None:
    edit = Edit(
        insertions=(
            Insertion(
                node_id=TINT,
                class_type="LayerColor: ColorBalance",
                on=(SAVE, "mask"),
                input="image",
            ),
        )
    )

    assert run(three_image(), edit, scope=TINT_SCOPE).objections


@pytest.mark.parametrize(
    ("class_type", "input"),
    [
        ("LayerColor: ColorBalance", "picture"),
        ("NoSuchNode", "image"),
        ("ImageToMask", "image"),
    ],
    ids=["input the class lacks", "class the catalog lacks", "output of the wrong type"],
)
def test_an_insertion_with_invalid_ports_is_rejected(class_type: str, input: str) -> None:
    insertion = Insertion(node_id=TINT, class_type=class_type, on=(SAVE, "images"), input=input)
    edit = Edit(insertions=(insertion,))

    assert run(three_image(), edit, scope=TINT_SCOPE).objections


def test_an_insertion_that_reuses_a_node_id_is_rejected() -> None:
    edit = Edit(
        insertions=(
            Insertion(
                node_id=GRAIN,
                class_type="LayerColor: ColorBalance",
                on=(SAVE, "images"),
                input="image",
            ),
        )
    )

    assert run(three_image(), edit, scope={SAVE, GRAIN}).objections


def test_an_inserted_value_outside_the_catalog_range_is_rejected() -> None:
    edit = Edit(
        insertions=(
            Insertion(
                node_id=TINT,
                class_type="LayerColor: ColorBalance",
                on=(SAVE, "images"),
                input="image",
                values={"cyan_red": 5.0},
            ),
        )
    )

    assert mentions(run(three_image(), edit, scope=TINT_SCOPE).objections, TINT)


@pytest.mark.parametrize(
    ("base", "edit", "scope", "protected"),
    [
        (three_image, TINT_AT_SAVE, TINT_SCOPE, (SAVE, "images")),
        (tinted, DROP_TEXTURE, DROP_SCOPE, (GRAIN, "image")),
        (tinted, DROP_TEXTURE, DROP_SCOPE, (BLEND, "blend_factor")),
        (tinted, DROP_TEXTURE, DROP_SCOPE, (TEXTURE, "image")),
    ],
    ids=["rewired by insertion", "rewired by removal", "on a removed node", "on a removed loader"],
)
def test_a_frozen_input_that_a_change_would_move_or_remove_is_rejected(
    base: Any, edit: Edit, scope: set[str], protected: tuple[str, str]
) -> None:
    result = run(base(), edit, scope=scope, frozen=frozenset({protected}))

    assert mentions(result.objections, protected[0], protected[1])


@pytest.mark.parametrize(
    ("node_id", "key", "value"),
    [(BLEND, "blend_factor", 0.15), (TEXTURE, "image", "input/texture.png")],
)
def test_a_pin_on_a_node_the_change_removes_is_rejected(node_id: str, key: str, value: Any) -> None:
    pin = PinnedInput(node_id=node_id, key=key, value=value)

    result = run(tinted(), DROP_TEXTURE, scope=DROP_SCOPE, pins=(pin,))

    assert mentions(result.objections, node_id)


def test_pins_and_freezes_elsewhere_stay_effective_and_do_not_object() -> None:
    base = tinted()
    pins = (
        PinnedInput(node_id=GRAIN, key="grain_power", value=0.37),
        PinnedInput(node_id=SAVE, key="filename_prefix", value="ComfyUI"),
    )
    frozen = frozenset({(MATCH, "method"), (TINT, "cyan_red")})

    result = run(base, DROP_TEXTURE, scope=DROP_SCOPE, pins=pins, frozen=frozen)

    assert result.objections == ()
    assert result.graph[GRAIN]["inputs"]["grain_power"] == 0.37
    assert result.graph[MATCH]["inputs"]["method"] == "reinhard"
    assert result.graph[TINT]["inputs"]["cyan_red"] == 0.05
