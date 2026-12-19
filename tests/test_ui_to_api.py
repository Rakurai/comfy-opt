"""R2 and R4 conversion, and the API-format rejection of R5: widget naming, links, constructs.

Expectations are hand-written API workflows for known UI exports, never produced by the code
under test.
"""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import ui_to_api
from tests.support.catalogs import (
    CHECKPOINT,
    CLIP_TEXT,
    EMPTY_LATENT,
    catalog,
    link,
    node_spec,
    t2i_catalog,
    widget,
)
from tests.support.ui import load_fixture, ui_node, ui_workflow


def test_text_to_image_converts_to_the_hand_written_template() -> None:
    # The fixture also carries a visual `groups` box, which is not a group node and must not
    # stop conversion. KSampler's widgets_values holds a UI-only "randomize" slot after the
    # seed; steps landing on 20 and cfg on 8 proves it was skipped, not shifted into steps.
    api = ui_to_api(load_fixture("t2i_ui.json"), t2i_catalog())

    assert api == load_fixture("t2i_api_expected.json")


def test_widget_converted_to_a_connection_takes_the_link_and_ignores_the_stored_value() -> None:
    source = node_spec("StringSource")
    ui = ui_workflow(
        [
            ui_node(1, "StringSource", outputs=["STRING"]),
            ui_node(2, "CLIPTextEncode", inputs=[("text", "STRING")], widgets=["stale text"]),
        ],
        [(1, 0, 2, 0)],
    )
    ui["nodes"][1]["inputs"][0]["widget"] = {"name": "text"}

    api = ui_to_api(ui, catalog(source, CLIP_TEXT))

    assert api["2"]["inputs"] == {"text": ["1", 0]}


@pytest.mark.parametrize("widgets", [[512, 512], [512, 512, 1, 7]])
def test_widget_count_that_disagrees_with_the_catalog_fails_naming_the_node(
    widgets: list[Any],
) -> None:
    ui = ui_workflow([ui_node(7, "EmptyLatentImage", widgets=widgets)], [])

    with pytest.raises(ComfyOptError) as raised:
        ui_to_api(ui, catalog(EMPTY_LATENT))

    assert raised.value.code == "widget_mismatch"
    assert raised.value.details["node_id"] == "7"
    assert raised.value.details["node_type"] == "EmptyLatentImage"


def test_node_type_missing_from_the_catalog_fails_naming_the_node() -> None:
    ui = load_fixture("t2i_ui.json")
    without_sampler = catalog(CHECKPOINT, CLIP_TEXT, EMPTY_LATENT)

    with pytest.raises(ComfyOptError) as raised:
        ui_to_api(ui, without_sampler)

    assert raised.value.code == "unknown_node_type"
    assert raised.value.details["node_id"] == "3"
    assert raised.value.details["node_type"] == "KSampler"


def test_group_node_fails_naming_the_node() -> None:
    ui = load_fixture("t2i_ui.json")
    ui["nodes"][1]["type"] = "workflow>PromptPair"

    with pytest.raises(ComfyOptError) as raised:
        ui_to_api(ui, t2i_catalog())

    assert raised.value.code == "unsupported_construct"
    assert raised.value.details["construct"] == "group_node"
    assert raised.value.details["node_id"] == "6"


def test_widget_values_follow_catalog_order_among_widgets_only() -> None:
    # Link inputs sit before the widgets in the node but the catalog may interleave them; the
    # widget values must follow catalog order among widgets only.
    interleaved = node_spec(
        "Interleaved", widget("first"), link("image"), widget("second"), link("mask")
    )
    ui = ui_workflow([ui_node(1, "Interleaved", widgets=["a", "b"])], [])

    api = ui_to_api(ui, catalog(interleaved))

    assert api["1"]["inputs"] == {"first": "a", "second": "b"}
