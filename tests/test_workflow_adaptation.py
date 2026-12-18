"""Adapting one selected effect from another workflow onto the current version, in memory.

The source is an older three-input workflow with a magnified region (crop, scale, a feathered
mask, a masked composite) and a separate layer of rain streaks. The current version has two inputs
and a tint, with controls that differ from the source's. The editor selects the magnified-region
nodes, says which current node feeds each connection that leaves the selection, and says which
current connection reads the result. Both graphs are hand-written, with source and current ids
that collide on purpose, and the expected graphs are specified from their connections, not read
back through the module under test.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from comfy_opt.construction import (  # type: ignore[attr-defined]  # entry points land with #182
    Selection,
    adapt,
)
from comfy_opt.core.bindings import Binding, Bindings
from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec
from comfy_opt.core.goal import InputSlot, PinnedInput
from comfy_opt.core.workflow_format import ApiWorkflow
from tests.support.construction import NODES
from tests.support.proposals import mentions

# The older workflow: Composition and Palette matched, Texture blended in, grain, the magnified
# region, then rain streaks screened over it.
S_TEXTURE, S_GRAIN = "203", "206"
S_CROP, S_LENS, S_MASK, S_FEATHER, S_GLASS = "207", "208", "209", "210", "211"
S_STREAKS, S_RAIN, S_SAVE = "217", "218", "219"

# The current version: two inputs, grain, a tint, and a save whose ids reuse two of the source's
# selected ids for other nodes.
COMPOSITION, PALETTE, MATCH, GRAIN = "101", "102", "103", "104"
TINT, SAVE = "209", "210"

# Where the selected nodes go in the current version.
CROP, LENS, MASK, FEATHER, GLASS = "301", "302", "303", "304", "305"
NEW_IDS = {S_CROP: CROP, S_LENS: LENS, S_MASK: MASK, S_FEATHER: FEATHER, S_GLASS: GLASS}
ADDED = set(NEW_IDS.values())

SLOTS = (
    InputSlot(name="Composition", node_id=COMPOSITION),
    InputSlot(name="Palette", node_id=PALETTE),
)
BINDINGS = Bindings(
    entries=(
        Binding(slot="Composition", image="input/composition.png", purpose="the scene to keep"),
        Binding(slot="Palette", image="input/palette.png", purpose="the colours to borrow"),
    )
)


def _glass_nodes() -> tuple[NodeSpec, ...]:
    def image(name: str) -> InputSpec:
        return InputSpec(name=name, kind="link", type="IMAGE")

    def mask(name: str, *, required: bool = True) -> InputSpec:
        return InputSpec(name=name, kind="link", type="MASK", required=required)

    def number(name: str, kind: str, low: float, high: float) -> InputSpec:
        return InputSpec(
            name=name, kind="widget", type=kind, default=low, minimum=low, maximum=high
        )

    def whole(name: str) -> InputSpec:
        return number(name, "INT", -4096, 4096)

    return (
        NodeSpec(
            class_type="ImageCrop",
            inputs=(image("image"), whole("width"), whole("height"), whole("x"), whole("y")),
            outputs=("IMAGE",),
        ),
        NodeSpec(
            class_type="ImageScale",
            inputs=(
                image("image"),
                InputSpec(
                    name="upscale_method",
                    kind="widget",
                    type="COMBO",
                    choices=("nearest", "bilinear", "bicubic"),
                ),
                whole("width"),
                whole("height"),
                InputSpec(
                    name="crop", kind="widget", type="COMBO", choices=("disabled", "center")
                ),
            ),
            outputs=("IMAGE",),
        ),
        NodeSpec(
            class_type="SolidMask",
            inputs=(number("value", "FLOAT", 0, 1), whole("width"), whole("height")),
            outputs=("MASK",),
        ),
        NodeSpec(
            class_type="FeatherMask",
            inputs=(mask("mask"), whole("left"), whole("top"), whole("right"), whole("bottom")),
            outputs=("MASK",),
        ),
        NodeSpec(
            class_type="ImageCompositeMasked",
            inputs=(
                image("destination"),
                image("source"),
                whole("x"),
                whole("y"),
                InputSpec(name="resize_source", kind="widget", type="BOOLEAN", default=False),
                mask("mask", required=False),
            ),
            outputs=("IMAGE",),
        ),
    )


def full_catalog(*, without: tuple[str, ...] = ()) -> NodeCatalog:
    nodes = {n.class_type: n for n in (*NODES, *_glass_nodes()) if n.class_type not in without}
    return NodeCatalog(nodes=nodes)


def _loader(image: str) -> dict[str, Any]:
    return {"class_type": "LoadImage", "inputs": {"image": image}}


def source() -> ApiWorkflow:
    """The older workflow. Every selected node and its neighbours carry settings the current
    version does not share."""
    return {
        "201": _loader("input/composition.png"),
        "202": _loader("input/palette.png"),
        S_TEXTURE: _loader("input/texture.png"),
        "204": {
            "class_type": "ColorMatch",
            "inputs": {
                "image_ref": ["202", 0],
                "image_target": ["201", 0],
                "method": "mkl",
                "strength": 1,
            },
        },
        "205": {
            "class_type": "ImageBlend",
            "inputs": {
                "image1": ["204", 0],
                "image2": [S_TEXTURE, 0],
                "blend_factor": 0.4,
                "blend_mode": "overlay",
            },
        },
        S_GRAIN: {
            "class_type": "LayerFilter: AddGrain",
            "inputs": {"image": ["205", 0], "grain_power": 0.2, "grain_scale": 2, "grain_sat": 0},
        },
        S_CROP: {
            "class_type": "ImageCrop",
            "inputs": {"image": [S_GRAIN, 0], "width": 96, "height": 80, "x": 40, "y": 24},
        },
        S_LENS: {
            "class_type": "ImageScale",
            "inputs": {
                "image": [S_CROP, 0],
                "upscale_method": "bicubic",
                "width": 160,
                "height": 128,
                "crop": "disabled",
            },
        },
        S_MASK: {
            "class_type": "SolidMask",
            "inputs": {"value": 1.0, "width": 160, "height": 128},
        },
        S_FEATHER: {
            "class_type": "FeatherMask",
            "inputs": {"mask": [S_MASK, 0], "left": 20, "top": 12, "right": 20, "bottom": 12},
        },
        S_GLASS: {
            "class_type": "ImageCompositeMasked",
            "inputs": {
                "destination": [S_GRAIN, 0],
                "source": [S_LENS, 0],
                "mask": [S_FEATHER, 0],
                "x": 8,
                "y": 16,
                "resize_source": False,
            },
        },
        "212": {
            "class_type": "EmptyImage",
            "inputs": {"width": 512, "height": 512, "batch_size": 1, "color": 0},
        },
        "213": {"class_type": "ImageAddNoise", "inputs": {"image": ["212", 0], "strength": 0.3}},
        "214": {"class_type": "ImageToMask", "inputs": {"image": ["213", 0], "channel": "red"}},
        "215": {"class_type": "ThresholdMask", "inputs": {"mask": ["214", 0], "value": 0.8}},
        "216": {"class_type": "MaskToImage", "inputs": {"mask": ["215", 0]}},
        S_STREAKS: {
            "class_type": "LayerFilter: MotionBlur",
            "inputs": {"image": ["216", 0], "angle": 70, "blur": 12},
        },
        S_RAIN: {
            "class_type": "ImageBlend",
            "inputs": {
                "image1": [S_GLASS, 0],
                "image2": [S_STREAKS, 0],
                "blend_factor": 0.9,
                "blend_mode": "screen",
            },
        },
        S_SAVE: {
            "class_type": "SaveImage",
            "inputs": {"images": [S_RAIN, 0], "filename_prefix": "source-run"},
        },
    }


def current() -> ApiWorkflow:
    """The version being edited: its own controls, tint and output prefix."""
    return {
        COMPOSITION: _loader("input/composition.png"),
        PALETTE: _loader("input/palette.png"),
        MATCH: {
            "class_type": "ColorMatch",
            "inputs": {
                "image_ref": [PALETTE, 0],
                "image_target": [COMPOSITION, 0],
                "method": "reinhard",
                "strength": 2.5,
            },
        },
        GRAIN: {
            "class_type": "LayerFilter: AddGrain",
            "inputs": {"image": [MATCH, 0], "grain_power": 0.37, "grain_scale": 1, "grain_sat": 1},
        },
        TINT: {
            "class_type": "LayerColor: ColorBalance",
            "inputs": {
                "image": [GRAIN, 0],
                "cyan_red": 0.05,
                "magenta_green": 0,
                "yellow_blue": 0,
            },
        },
        SAVE: {
            "class_type": "SaveImage",
            "inputs": {"images": [TINT, 0], "filename_prefix": "current-run"},
        },
    }


def glass(
    *,
    nodes: dict[str, str] | None = None,
    feeds: dict[tuple[str, str], tuple[str, int]] | None = None,
    result: tuple[str, int] = (S_GLASS, 0),
    on: tuple[str, str] = (SAVE, "images"),
) -> Any:
    """The editor's choice: the five magnified-region nodes, both connections that leave them
    fed from the tint, and the save reading the composite."""
    return Selection(
        nodes=NEW_IDS if nodes is None else nodes,
        feeds=(
            {(S_CROP, "image"): (TINT, 0), (S_GLASS, "destination"): (TINT, 0)}
            if feeds is None
            else feeds
        ),
        result=result,
        on=on,
    )


def run(
    selection: Any = None,
    *,
    base: ApiWorkflow | None = None,
    scope: set[str] | None = None,
    catalog: NodeCatalog | None = None,
    pins: tuple[PinnedInput, ...] = (),
    frozen: frozenset[tuple[str, str]] = frozenset(),
) -> Any:
    return adapt(
        source(),
        glass() if selection is None else selection,
        current() if base is None else base,
        slots=SLOTS,
        bindings=BINDINGS,
        catalog=full_catalog() if catalog is None else catalog,
        scope={SAVE, *ADDED} if scope is None else scope,
        pins=pins,
        frozen=frozen,
    )


def node_changes(result: Any) -> set[tuple[str, str]]:
    return {(c.node_id, c.kind) for c in result.difference.nodes}


def link_changes(result: Any) -> set[tuple[str, str, str]]:
    return {(c.node_id, c.key, c.kind) for c in result.difference.links}


# R4a, R4b: bring over only the selected effect


def test_only_the_selected_effect_enters_the_current_version_and_everything_else_stays() -> None:
    base = current()

    result = run()

    assert result.objections == ()
    graph = result.graph
    assert set(graph) == {*base, *ADDED}
    assert {graph[n]["class_type"] for n in ADDED} == {
        "ImageCrop",
        "ImageScale",
        "SolidMask",
        "FeatherMask",
        "ImageCompositeMasked",
    }
    assert all(graph[n] == node for n, node in base.items() if n != SAVE)
    assert graph[TINT]["class_type"] == "LayerColor: ColorBalance"
    assert graph[SAVE]["inputs"] == {"images": [GLASS, 0], "filename_prefix": "current-run"}
    assert result.slots == SLOTS
    assert result.bindings == BINDINGS


def test_the_effect_keeps_its_internal_wiring_and_settings_and_reads_the_chosen_nodes() -> None:
    result = run()

    assert result.graph[CROP] == {
        "class_type": "ImageCrop",
        "inputs": {"image": [TINT, 0], "width": 96, "height": 80, "x": 40, "y": 24},
    }
    assert result.graph[LENS] == {
        "class_type": "ImageScale",
        "inputs": {
            "image": [CROP, 0],
            "upscale_method": "bicubic",
            "width": 160,
            "height": 128,
            "crop": "disabled",
        },
    }
    assert result.graph[MASK] == {
        "class_type": "SolidMask",
        "inputs": {"value": 1.0, "width": 160, "height": 128},
    }
    assert result.graph[FEATHER] == {
        "class_type": "FeatherMask",
        "inputs": {"mask": [MASK, 0], "left": 20, "top": 12, "right": 20, "bottom": 12},
    }
    assert result.graph[GLASS] == {
        "class_type": "ImageCompositeMasked",
        "inputs": {
            "destination": [TINT, 0],
            "source": [LENS, 0],
            "mask": [FEATHER, 0],
            "x": 8,
            "y": 16,
            "resize_source": False,
        },
    }


def test_the_difference_is_the_selected_nodes_and_the_one_connection_that_now_reads_them() -> None:
    result = run()

    assert node_changes(result) == {(n, "added") for n in ADDED}
    assert link_changes(result) == {
        (SAVE, "images", "changed"),
        (CROP, "image", "added"),
        (LENS, "image", "added"),
        (FEATHER, "mask", "added"),
        (GLASS, "destination", "added"),
        (GLASS, "source", "added"),
        (GLASS, "mask", "added"),
    }
    assert {c.node_id for c in result.difference.controls} <= ADDED
    rewired = next(c for c in result.difference.links if c.node_id == SAVE)
    assert (rewired.before.source_node, rewired.after.source_node) == (TINT, GLASS)
    kept = {(e.node_id, e.key, e.source_node) for e in result.difference.preserved_links}
    assert (TINT, "image", GRAIN) in kept
    assert (GRAIN, "image", MATCH) in kept


def test_the_editor_chooses_where_the_effect_is_fed_and_which_connection_reads_it() -> None:
    selection = glass(
        feeds={(S_CROP, "image"): (GRAIN, 0), (S_GLASS, "destination"): (GRAIN, 0)},
        on=(TINT, "image"),
    )

    result = run(selection, scope={TINT, *ADDED})

    assert result.objections == ()
    assert result.graph[CROP]["inputs"]["image"] == [GRAIN, 0]
    assert result.graph[GLASS]["inputs"]["destination"] == [GRAIN, 0]
    assert result.graph[TINT]["inputs"]["image"] == [GLASS, 0]
    assert result.graph[SAVE] == current()[SAVE]


def test_neither_workflow_is_edited() -> None:
    original, base, selection = source(), current(), glass()
    before = copy.deepcopy((original, base, selection))

    for scope in ({SAVE, *ADDED}, set()):
        adapt(
            original,
            selection,
            base,
            slots=SLOTS,
            bindings=BINDINGS,
            catalog=full_catalog(),
            scope=scope,
        )

    assert (original, base, selection) == before


# R4b: a source id that the current version uses for something else


def test_a_selected_node_kept_under_an_id_the_current_version_uses_does_not_overwrite_it() -> None:
    base = current()
    nodes = {**NEW_IDS, S_MASK: TINT}

    result = run(glass(nodes=nodes), scope={SAVE, TINT, *ADDED})

    assert mentions(result.objections, TINT)
    assert result.graph[TINT] == base[TINT]


# R4c: refuse what the selection leaves unresolved


@pytest.mark.parametrize(
    ("selection", "needles"),
    [
        (glass(feeds={(S_GLASS, "destination"): (TINT, 0)}), (S_CROP, "image")),
        (
            glass(
                feeds={
                    (S_CROP, "image"): (TINT, 0),
                    (S_GLASS, "destination"): (TINT, 0),
                    (S_LENS, "image"): (TINT, 0),
                }
            ),
            (S_LENS, "image"),
        ),
        (glass(nodes={**NEW_IDS, "299": "306"}), ("299",)),
        (glass(nodes={**NEW_IDS, S_TEXTURE: "306"}), (S_TEXTURE,)),
        (glass(result=(S_RAIN, 0)), (S_RAIN,)),
        (glass(on=(SAVE, "mask")), (SAVE, "mask")),
    ],
    ids=[
        "an input from outside the selection with no chosen feed",
        "a feed for a connection inside the selection",
        "a node the source does not have",
        "an image input the current version supplies separately",
        "a result outside the selection",
        "a connection the current version does not have",
    ],
)
def test_a_selection_that_leaves_something_unresolved_is_refused_naming_it(
    selection: Any, needles: tuple[str, ...]
) -> None:
    result = run(selection)

    assert mentions(result.objections, *needles)


# R4c: the same domain checks as editing


@pytest.mark.parametrize(
    ("options", "needles"),
    [
        ({"selection": glass(feeds={(S_CROP, "image"): ("999", 0)})}, ("999",)),
        (
            {"catalog": full_catalog(without=("ImageCompositeMasked",))},
            (GLASS, "ImageCompositeMasked"),
        ),
        ({"scope": ADDED}, (SAVE,)),
        ({"scope": {SAVE, *ADDED} - {MASK}}, (MASK,)),
        ({"frozen": frozenset({(SAVE, "images")})}, (SAVE, "images")),
        ({"pins": (PinnedInput(node_id=SAVE, key="images", value=[TINT, 0]),)}, (SAVE,)),
    ],
    ids=[
        "a feed from a node the current version lacks",
        "an operation that is not installed",
        "the rewired connection outside the grant",
        "an added node outside the grant",
        "a frozen input the effect would rewire",
        "a pinned input the effect would rewire",
    ],
)
def test_the_effect_is_judged_by_the_same_checks_as_an_edit(
    options: dict[str, Any], needles: tuple[str, ...]
) -> None:
    result = run(**options)

    assert mentions(result.objections, *needles)
