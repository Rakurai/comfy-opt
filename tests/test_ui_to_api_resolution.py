"""R3: muted nodes drop, bypassed nodes rewire through, reroutes and primitives resolve.

Each graph is a small hand-built UI workflow; the expected template is written out by hand
from the stated frontend behavior.
"""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import required_node_types, ui_to_api
from tests.support.catalogs import (
    CHECKPOINT,
    EMPTY_LATENT,
    LATENT_UPSCALE,
    SAVE_IMAGE,
    VAE_DECODE,
    catalog,
)
from tests.support.ui import ACTIVE, BYPASSED, MUTED, ui_node, ui_workflow

DECODE_CATALOG = catalog(CHECKPOINT, EMPTY_LATENT, LATENT_UPSCALE, VAE_DECODE, SAVE_IMAGE)


def latent_through_upscale(mode: int) -> dict[str, Any]:
    """Checkpoint(1) and EmptyLatent(2) -> LatentUpscaleBy(3, `mode`) -> VAEDecode(4) -> Save(5)."""
    return ui_workflow(
        [
            ui_node(1, "CheckpointLoaderSimple", outputs=["MODEL", "CLIP", "VAE"],
                    widgets=["m.safetensors"]),
            ui_node(2, "EmptyLatentImage", outputs=["LATENT"], widgets=[64, 64, 1]),
            ui_node(3, "LatentUpscaleBy", mode=mode, inputs=[("samples", "LATENT")],
                    outputs=["LATENT"], widgets=["nearest-exact", 1.5]),
            ui_node(4, "VAEDecode", inputs=[("samples", "LATENT"), ("vae", "VAE")],
                    outputs=["IMAGE"]),
            ui_node(5, "SaveImage", inputs=[("images", "IMAGE")], widgets=["out"]),
        ],
        [(2, 0, 3, 0), (3, 0, 4, 0), (1, 2, 4, 1), (4, 0, 5, 0)],
    )


def test_muted_node_is_dropped_and_nothing_refers_to_it() -> None:
    api = ui_to_api(latent_through_upscale(MUTED), DECODE_CATALOG)

    assert set(api) == {"1", "2", "4", "5"}
    assert api["4"]["inputs"] == {"vae": ["1", 2]}
    assert api["5"]["inputs"] == {"images": ["4", 0], "filename_prefix": "out"}


def test_bypassed_node_is_rewired_through_to_its_matching_input() -> None:
    api = ui_to_api(latent_through_upscale(BYPASSED), DECODE_CATALOG)

    assert set(api) == {"1", "2", "4", "5"}
    assert api["4"]["inputs"] == {"samples": ["2", 0], "vae": ["1", 2]}


def test_bypass_forwards_the_input_whose_type_matches_the_output_not_the_first_input() -> None:
    mixer = ui_node(3, "TwoInputMixer", mode=BYPASSED,
                    inputs=[("pixels", "IMAGE"), ("latent", "LATENT")], outputs=["LATENT"])
    ui = ui_workflow(
        [
            ui_node(1, "CheckpointLoaderSimple", outputs=["MODEL", "CLIP", "VAE"],
                    widgets=["m.safetensors"]),
            ui_node(2, "EmptyLatentImage", outputs=["LATENT"], widgets=[64, 64, 1]),
            mixer,
            ui_node(4, "VAEDecode", inputs=[("samples", "LATENT"), ("vae", "VAE")],
                    outputs=["IMAGE"]),
        ],
        # An IMAGE-typed first input is not wired; only the LATENT input has a source.
        [(2, 0, 3, 1), (3, 0, 4, 0), (1, 2, 4, 1)],
    )

    api = ui_to_api(ui, catalog(CHECKPOINT, EMPTY_LATENT, VAE_DECODE))

    assert api["4"]["inputs"]["samples"] == ["2", 0]


def test_bypassed_node_with_no_input_of_the_output_type_cannot_be_resolved() -> None:
    ui = latent_through_upscale(BYPASSED)
    ui["nodes"][2]["inputs"][0]["type"] = "IMAGE"

    with pytest.raises(ComfyOptError) as raised:
        ui_to_api(ui, DECODE_CATALOG)

    assert raised.value.code == "unresolvable_bypass"
    assert raised.value.details["node_id"] == "3"


def test_muted_and_bypassed_nodes_need_no_catalog_entry() -> None:
    ui = latent_through_upscale(BYPASSED)
    ui["nodes"][2]["type"] = "NotInstalledCustomNode"
    without_it = catalog(CHECKPOINT, EMPTY_LATENT, VAE_DECODE, SAVE_IMAGE)

    api = ui_to_api(ui, without_it)

    assert api["4"]["inputs"]["samples"] == ["2", 0]
    assert "NotInstalledCustomNode" not in required_node_types(ui)


def test_reroute_chain_resolves_to_the_source() -> None:
    ui = ui_workflow(
        [
            ui_node(1, "CheckpointLoaderSimple", outputs=["MODEL", "CLIP", "VAE"],
                    widgets=["m.safetensors"]),
            ui_node(2, "EmptyLatentImage", outputs=["LATENT"], widgets=[64, 64, 1]),
            ui_node(3, "Reroute", inputs=[("", "*")], outputs=["LATENT"]),
            ui_node(6, "Reroute", inputs=[("", "*")], outputs=["LATENT"]),
            ui_node(4, "VAEDecode", inputs=[("samples", "LATENT"), ("vae", "VAE")],
                    outputs=["IMAGE"]),
        ],
        [(2, 0, 3, 0), (3, 0, 6, 0), (6, 0, 4, 0), (1, 2, 4, 1)],
    )

    api = ui_to_api(ui, catalog(CHECKPOINT, EMPTY_LATENT, VAE_DECODE))

    assert set(api) == {"1", "2", "4"}
    assert api["4"]["inputs"] == {"samples": ["2", 0], "vae": ["1", 2]}


@pytest.mark.parametrize("control_slot", [[], ["fixed"]])
def test_primitive_supplies_its_value_to_the_widget_it_feeds(control_slot: list[str]) -> None:
    primitive = ui_node(1, "PrimitiveNode", outputs=["INT"], widgets=[512, *control_slot])
    latent = ui_node(2, "EmptyLatentImage", inputs=[("width", "INT")], outputs=["LATENT"],
                     widgets=[999, 256, 1])
    ui = ui_workflow([primitive, latent], [(1, 0, 2, 0)])
    ui["nodes"][1]["inputs"][0]["widget"] = {"name": "width"}

    api = ui_to_api(ui, catalog(EMPTY_LATENT))

    assert api == {"2": {"class_type": "EmptyLatentImage",
                         "inputs": {"width": 512, "height": 256, "batch_size": 1}}}


def test_note_nodes_are_dropped() -> None:
    ui = ui_workflow(
        [
            ui_node(1, "EmptyLatentImage", outputs=["LATENT"], widgets=[64, 64, 1]),
            ui_node(2, "Note", widgets=["remember to lower steps"]),
            ui_node(3, "MarkdownNote", widgets=["# notes"]),
        ],
        [],
    )

    api = ui_to_api(ui, catalog(EMPTY_LATENT))

    assert set(api) == {"1"}
    assert required_node_types(ui) == {"EmptyLatentImage"}


def test_required_node_types_excludes_everything_that_does_not_survive() -> None:
    ui = latent_through_upscale(MUTED)

    assert required_node_types(ui) == {
        "CheckpointLoaderSimple",
        "EmptyLatentImage",
        "VAEDecode",
        "SaveImage",
    }
    assert required_node_types(latent_through_upscale(ACTIVE)) >= {"LatentUpscaleBy"}
