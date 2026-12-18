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
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError, McpSession
from comfy_opt.core.catalog import InputSpec
from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from tests.support.mcp_fakes import (
    NODE_INFO,
    Reply,
    ScriptedSession,
    capped_listing,
    client_over,
    node_info_replying,
    raw_entry_map,
    recorded_node_info,
    reply,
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


def shape(inputs: tuple[InputSpec, ...]) -> tuple[InputSpec, ...]:
    """Each input reduced to its name, kind and control flag, the shape these tests pin."""
    return tuple(
        widget(i.name, control=i.control_after_generate) if i.kind == "widget" else link(i.name)
        for i in inputs
    )


def recorded_client() -> tuple[ComfyClient, ScriptedSession]:
    session = ScriptedSession(recorded_node_info())
    return client_over(session), session


def test_catalog_names_each_input_in_the_ui_order_with_widget_or_link_kind() -> None:
    client, _ = recorded_client()
    with client:
        catalog = client.node_catalog(["KSampler", "CheckpointLoaderSimple"])

    assert shape(catalog.nodes["KSampler"].inputs) == (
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
    assert shape(catalog.nodes["CheckpointLoaderSimple"].inputs) == (widget("ckpt_name"),)


def test_seed_inputs_that_ask_for_control_after_generate_are_flagged() -> None:
    client, _ = recorded_client()
    with client:
        catalog = client.node_catalog(["KSamplerAdvanced"])

    seed = next(i for i in catalog.nodes["KSamplerAdvanced"].inputs if i.name == "noise_seed")
    assert seed.control_after_generate


def test_input_order_overrides_declaration_order_and_optional_inputs_follow_required() -> None:
    session = ScriptedSession(node_info_replying(raw_entry_map(EXAMPLE_NODE)))
    with client_over(session) as client:
        catalog = client.node_catalog(["ExampleNode"])

    # COMBO, BOOLEAN and STRING are widgets; forceInput STRING and MASK/IMAGE are links.
    assert shape(catalog.nodes["ExampleNode"].inputs) == (
        widget("text"),
        widget("flip"),
        link("image"),
        widget("mode"),
        widget("strength"),
        link("mask"),
        link("prompt_override"),
    )


def test_one_verbose_query_per_type_and_longer_matching_names_are_not_mistaken_for_it() -> None:
    # The recorded answer for this filter also carries KSamplerAdvanced and KSamplerSelect.
    client, session = recorded_client()
    with client:
        catalog = client.node_catalog(["KSampler"])

    assert session.calls == [
        ("create_workflow", {"action": "node_info", "node_type": "KSampler", "verbose": True})
    ]
    assert set(catalog.nodes) == {"KSampler"}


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


def test_other_types_in_the_same_read_do_not_hide_the_unresolved_one() -> None:
    names = ["ImageResize", *(f"ImageResizeVariant{n}" for n in range(24))]

    def answer(arguments: dict[str, Any]) -> Reply:
        if arguments["node_type"] == "ImageResize":
            return reply(capped_listing(names))
        return reply(raw_entry_map(EXAMPLE_NODE))

    session = ScriptedSession({NODE_INFO: answer})
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.node_catalog(["ExampleNode", "ImageResize"])

    assert raised.value.details["node_type"] == "ImageResize"


def test_catalog_read_blocks_inside_a_running_event_loop() -> None:
    async def inside_a_loop() -> set[str]:
        client, _ = recorded_client()
        with client:
            return set(client.node_catalog(["KSampler"]).nodes)

    assert asyncio.run(inside_a_loop()) == {"KSampler"}


def test_leaving_the_client_closes_the_session() -> None:
    client, session = recorded_client()
    with client:
        client.node_catalog(["KSampler"])

    assert session.closed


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


def test_entry_without_an_input_schema_is_reported_not_guessed() -> None:
    summarized: dict[str, Any] = {"name": "SummarizedNode", "display_name": "Summarized"}
    session = ScriptedSession(node_info_replying(raw_entry_map(summarized)))
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.node_catalog(["SummarizedNode"])

    assert raised.value.code == "catalog_unrecognized"
    assert raised.value.details["node_type"] == "SummarizedNode"


def test_sparse_and_malformed_facts_leave_the_optional_fields_unset() -> None:
    sparse = {
        **EXAMPLE_NODE,
        "input": {"required": {"a": ["INT", {"min": True, "max": "x"}], "b": [["x", 1]]}},
        "input_order": None,
        "output": "IMAGE",
    }
    with client_over(ScriptedSession(node_info_replying(raw_entry_map(sparse)))) as client:
        node = client.node_catalog(["ExampleNode"]).nodes["ExampleNode"]

    a, b = node.inputs
    assert (a.type, a.default, a.minimum, a.maximum, a.choices) == ("INT", None, None, None, None)
    assert (b.type, b.choices) == ("COMBO", None)
    assert node.outputs == ()
