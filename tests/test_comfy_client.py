"""R8: the facade's node-catalog read, tested against a fake MCP session.

ASSUMED SHAPE. No recorded `get_node_info` output exists yet. `fixtures/node_info_object_info.json`
is hand-written in ComfyUI's `/object_info` format, and `FakeSession` serves it as the JSON text
of one tool-result content block, filtered by case-insensitive substring on the requested node
type. The live smoke import is what shows whether the real server's output matches. When the
engineer records a real sample, replace the fixture and keep these assertions.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp.types import CallToolResult, TextContent

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError, McpSession
from comfy_opt.core.catalog import InputSpec
from comfy_opt.core.errors import ComfyOptError
from tests.support.ui import load_fixture


class FakeSession:
    def __init__(self, text: str | None = None, *, is_error: bool = False) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.closed = False
        self._text = text
        self._is_error = is_error

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        self.calls.append((name, arguments))
        if self._text is not None:
            text = self._text
        else:
            wanted = arguments["node_type"].lower()
            matches = {
                k: v for k, v in load_fixture("node_info_object_info.json").items()
                if wanted in k.lower()
            }
            text = json.dumps(matches)
        return CallToolResult(
            content=[TextContent(type="text", text=text)], isError=self._is_error
        )


def client_over(session: FakeSession) -> ComfyClient:
    @asynccontextmanager
    async def open_session() -> AsyncIterator[McpSession]:
        try:
            yield session
        finally:
            session.closed = True

    return ComfyClient(open_session)


def widget(name: str, *, control: bool = False) -> InputSpec:
    return InputSpec(name=name, kind="widget", control_after_generate=control)


def link(name: str) -> InputSpec:
    return InputSpec(name=name, kind="link")


def test_catalog_names_each_input_in_the_ui_order_with_widget_or_link_kind() -> None:
    with client_over(FakeSession()) as client:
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
    with client_over(FakeSession()) as client:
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


def test_one_exact_type_per_query_and_longer_matching_names_are_not_mistaken_for_it() -> None:
    session = FakeSession()
    with client_over(session) as client:
        catalog = client.node_catalog(["KSampler"])

    assert session.calls == [("get_node_info", {"node_type": "KSampler"})]
    assert set(catalog.nodes) == {"KSampler"}


def test_type_the_server_does_not_list_is_absent_from_the_catalog() -> None:
    with client_over(FakeSession()) as client:
        catalog = client.node_catalog(["KSampler", "NotInstalled"])

    assert set(catalog.nodes) == {"KSampler"}


def test_catalog_read_blocks_inside_a_running_event_loop() -> None:
    async def inside_a_loop() -> set[str]:
        with client_over(FakeSession()) as client:
            return set(client.node_catalog(["KSampler"]).nodes)

    assert asyncio.run(inside_a_loop()) == {"KSampler"}


def test_leaving_the_client_closes_the_session() -> None:
    session = FakeSession()
    with client_over(session) as client:
        client.node_catalog(["KSampler"])

    assert session.closed


def test_tool_error_is_a_typed_unreachable_error_not_an_empty_catalog() -> None:
    session = FakeSession("connect ECONNREFUSED 127.0.0.1:8188", is_error=True)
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
    ("text", "node_type"),
    [
        ("this is not json", "KSampler"),
        (json.dumps({"KSampler": {"name": "KSampler"}}), "KSampler"),
        (json.dumps(["KSampler"]), "KSampler"),
    ],
)
def test_output_that_does_not_carry_input_definitions_is_reported_not_guessed(
    text: str, node_type: str
) -> None:
    with client_over(FakeSession(text)) as client, pytest.raises(ComfyOptError) as raised:
        client.node_catalog([node_type])

    assert raised.value.code == "catalog_unrecognized"
    assert not isinstance(raised.value, ComfyUnreachableError)


def test_summarized_entry_without_an_input_schema_is_reported_not_guessed() -> None:
    # The server returns only a summary when many node types match the filter.
    with client_over(FakeSession()) as client, pytest.raises(ComfyOptError) as raised:
        client.node_catalog(["SummarizedNode"])

    assert raised.value.code == "catalog_unrecognized"
    assert raised.value.details["node_type"] == "SummarizedNode"
