"""R2 and R4 conversion, and the API-format rejection of R5: widget naming, links, constructs.

Expectations are hand-written API workflows for known UI exports, never produced by the code
under test.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import required_node_types, ui_to_api
from tests.support.catalogs import (
    CHECKPOINT,
    CLIP_TEXT,
    EMPTY_LATENT,
    KSAMPLER,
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


def test_required_node_types_are_the_catalog_lookups_import_must_make() -> None:
    types = required_node_types(load_fixture("t2i_ui.json"))

    assert types == {
        "CheckpointLoaderSimple",
        "CLIPTextEncode",
        "EmptyLatentImage",
        "KSampler",
        "VAEDecode",
        "SaveImage",
    }


def test_widget_without_a_control_slot_consumes_exactly_one_value() -> None:
    ui = ui_workflow(
        [ui_node(1, "EmptyLatentImage", widgets=[640, 480, 2])], []
    )

    api = ui_to_api(ui, catalog(EMPTY_LATENT))

    assert api == {"1": {"class_type": "EmptyLatentImage",
                         "inputs": {"width": 640, "height": 480, "batch_size": 2}}}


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


def test_subgraph_instance_fails_naming_the_node() -> None:
    subgraph_id = "8a1f3c52-0000-4000-8000-000000000001"
    ui = load_fixture("t2i_ui.json")
    ui["definitions"] = {"subgraphs": [{"id": subgraph_id, "name": "Sampling stage"}]}
    ui["nodes"][4]["type"] = subgraph_id

    with pytest.raises(ComfyOptError) as raised:
        ui_to_api(ui, t2i_catalog())

    assert raised.value.code == "unsupported_construct"
    assert raised.value.details["construct"] == "subgraph"
    assert raised.value.details["node_id"] == "3"


def test_required_node_types_reports_unsupported_constructs_before_any_catalog_read() -> None:
    ui = load_fixture("t2i_ui.json")
    ui["nodes"][1]["type"] = "workflow>PromptPair"

    with pytest.raises(ComfyOptError) as raised:
        required_node_types(ui)

    assert raised.value.code == "unsupported_construct"


def test_api_format_input_is_rejected_with_a_clear_error() -> None:
    api_format = load_fixture("t2i_api_expected.json")

    for operation in (
        lambda: ui_to_api(api_format, t2i_catalog()),
        lambda: required_node_types(api_format),
    ):
        with pytest.raises(ComfyOptError) as raised:
            operation()
        assert raised.value.code == "api_format_rejected"


@pytest.mark.parametrize("document", [{}, {"nodes": "not a list", "links": []}, {"links": []}])
def test_input_that_is_neither_ui_nor_api_format_is_invalid(document: dict[str, Any]) -> None:
    with pytest.raises(ComfyOptError) as raised:
        required_node_types(document)

    assert raised.value.code == "invalid_workflow"


def test_conversion_leaves_its_input_untouched() -> None:
    ui = load_fixture("t2i_ui.json")
    before = copy.deepcopy(ui)

    ui_to_api(ui, t2i_catalog())

    assert ui == before


def test_widget_values_follow_catalog_order_among_widgets_only() -> None:
    # Link inputs sit before the widgets in the node but the catalog may interleave them; the
    # widget values must follow catalog order among widgets only.
    interleaved = node_spec(
        "Interleaved", widget("first"), link("image"), widget("second"), link("mask")
    )
    ui = ui_workflow([ui_node(1, "Interleaved", widgets=["a", "b"])], [])

    api = ui_to_api(ui, catalog(interleaved))

    assert api["1"]["inputs"] == {"first": "a", "second": "b"}


def test_control_widget_after_a_seed_is_skipped_on_a_node_with_no_connections() -> None:
    widgets = [5, "fixed", 4, 7.5, "euler", "simple", 0.5]
    ui = ui_workflow([ui_node(1, "KSampler", widgets=widgets)], [])

    api = ui_to_api(ui, catalog(KSAMPLER))

    assert api["1"]["inputs"] == {
        "seed": 5,
        "steps": 4,
        "cfg": 7.5,
        "sampler_name": "euler",
        "scheduler": "simple",
        "denoise": 0.5,
    }
