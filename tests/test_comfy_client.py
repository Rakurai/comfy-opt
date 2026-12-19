"""R2: the facade's node-catalog read from the pinned release's `create_workflow` `node_info`.

Responses come from `tests/support/mcp_fakes.py`. `fixtures/node_info_pinned.json` carries the
recorded server answers; its `provenance.status` says whether a live server produced them or
they are still hand-built from the pinned server's source (see the fixture and
`scripts/record_node_info_fixture.py`). Inline responses cover shapes a stock install cannot
produce on demand: a cap overflow naming a real class type and an input mix of every kind.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError, McpSession
from comfy_opt.core.catalog import InputSpec
from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from tests.support.mcp_fakes import (
    ScriptedSession,
    capped_listing,
    client_over,
    node_info_replying,
    raw_entry_map,
    recorded_node_info,
)

EXAMPLE_NODE = {
    "input": {
        "required": {
            "image": ["IMAGE"],
            "mode": ["COMBO", {"options": ["a", "b"]}],
            "text": ["STRING", {"multiline": True}],
            "flip": ["BOOLEAN", {"default": False}],
        },
        "optional": {
            "mask": ["MASK"],
            "prompt_override": ["STRING", {"forceInput": True}],
            "strength": ["FLOAT", {"default": 1.0}],
        },
    },
    "input_order": {
        "required": ["text", "flip", "image", "mode"],
        "optional": ["strength", "mask", "prompt_override"],
    },
    "output": ["IMAGE"],
    "name": "ExampleNode",
    "display_name": "Example",
    "category": "test",
}


def widget(name: str, *, control: bool = False) -> InputSpec:
    return InputSpec(name=name, kind="widget", control_after_generate=control)


def link(name: str) -> InputSpec:
    return InputSpec(name=name, kind="link")


def recorded_client() -> tuple[ComfyClient, ScriptedSession]:
    session = ScriptedSession(recorded_node_info())
    return client_over(session), session


def test_catalog_names_each_input_in_the_ui_order_with_widget_or_link_kind() -> None:
    client, _ = recorded_client()
    with client:
        catalog = client.node_catalog(["KSampler", "CheckpointLoaderSimple"])

    assert catalog.nodes["KSampler"].inputs == (
        link("model"),
        widget("seed", control=True),
        widget("steps"),
        widget("cfg"),
        widget("sampler_name"),
        widget("scheduler"),
        link("positive"),
        link("negative"),
        link("latent_image"),
        widget("denoise"),
    )
    assert catalog.nodes["CheckpointLoaderSimple"].inputs == (widget("ckpt_name"),)


def test_input_order_overrides_declaration_order_and_optional_inputs_follow_required() -> None:
    session = ScriptedSession(node_info_replying(raw_entry_map(EXAMPLE_NODE)))
    with client_over(session) as client:
        catalog = client.node_catalog(["ExampleNode"])

    # COMBO, BOOLEAN and STRING are widgets; forceInput STRING and MASK/IMAGE are links.
    assert catalog.nodes["ExampleNode"].inputs == (
        widget("text"),
        widget("flip"),
        link("image"),
        widget("mode"),
        widget("strength"),
        link("mask"),
        link("prompt_override"),
    )


def test_the_entry_whose_name_equals_the_requested_type_wins_over_longer_matching_names() -> None:
    longer = [
        {**EXAMPLE_NODE, "name": "ExampleNodeAdvanced"},
        {**EXAMPLE_NODE, "name": "ExampleNodeSelect"},
    ]
    exact = {"name": "ExampleNode", "input": {"required": {"text": ["STRING"]}}}
    session = ScriptedSession(node_info_replying(raw_entry_map(*longer, exact)))
    with client_over(session) as client:
        catalog = client.node_catalog(["ExampleNode"])

    assert catalog.nodes["ExampleNode"].inputs == (widget("text"),)


def test_type_the_server_does_not_have_is_absent_from_the_catalog() -> None:
    # The server answers a filter with no match in prose, not as an error or an empty object.
    client, _ = recorded_client()
    with client:
        catalog = client.node_catalog(["KSampler", "NoSuchNodeXyz"])

    assert set(catalog.nodes) == {"KSampler"}


def test_capped_listing_that_does_not_list_the_type_means_the_type_is_absent() -> None:
    # "Image" is a filter, not a class type; the recorded answer is the over-cap name list.
    client, _ = recorded_client()
    with client:
        catalog = client.node_catalog(["Image", "KSampler"])

    assert set(catalog.nodes) == {"KSampler"}


def test_type_listed_among_more_matches_than_the_cap_fails_naming_the_type() -> None:
    names = ["ImageResize", *(f"ImageResizeVariant{n}" for n in range(24))]
    session = ScriptedSession(node_info_replying(capped_listing(names)))
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.node_catalog(["ImageResize"])

    error = raised.value
    assert error.code == "catalog_unresolved"
    assert error.code in ERROR_CODES
    assert not isinstance(error, ComfyUnreachableError)
    assert error.details["node_type"] == "ImageResize"
    assert "ImageResize" in error.message


def test_catalog_read_blocks_inside_a_running_event_loop() -> None:
    async def inside_a_loop() -> set[str]:
        client, _ = recorded_client()
        with client:
            return set(client.node_catalog(["KSampler"]).nodes)

    assert asyncio.run(inside_a_loop()) == {"KSampler"}


def test_tool_error_is_a_typed_unreachable_error_not_an_empty_catalog() -> None:
    session = ScriptedSession(
        node_info_replying("connect ECONNREFUSED 127.0.0.1:8188", is_error=True)
    )
    with client_over(session) as client, pytest.raises(ComfyUnreachableError) as raised:
        client.node_catalog(["KSampler"])

    assert raised.value.code == "comfy_unreachable"
    assert "ECONNREFUSED" in json.dumps(raised.value.to_wire())


def test_session_that_cannot_start_is_a_typed_unreachable_error() -> None:
    @asynccontextmanager
    async def cannot_start() -> AsyncIterator[McpSession]:
        raise OSError("npx: command not found")
        yield  # pragma: no cover

    with ComfyClient(cannot_start) as client, pytest.raises(ComfyUnreachableError) as raised:
        client.node_catalog(["KSampler"])

    assert raised.value.code == "comfy_unreachable"


@pytest.mark.parametrize(
    "text",
    [
        "this is not json",
        json.dumps({"KSampler": {"name": "KSampler"}}),
        json.dumps(["KSampler"]),
        json.dumps({"count": 1, "nodes": "KSampler"}),
    ],
)
def test_output_that_does_not_carry_input_definitions_is_reported_not_guessed(text: str) -> None:
    session = ScriptedSession(node_info_replying(text))
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.node_catalog(["KSampler"])

    assert raised.value.code == "catalog_unrecognized"
    assert not isinstance(raised.value, ComfyUnreachableError)
