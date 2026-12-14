"""R1: the facade launches the pinned release and names only tools and actions the primer lists.

The primer's tool-mapping table is the oracle (`tests/support/primer.py`), read at test time.
"""

from __future__ import annotations

import ast
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp import StdioServerParameters

from comfy_opt import comfy_client
from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError
from tests.support.mcp_fakes import (
    ENQUEUE,
    QUEUE_STATUS,
    STRIP,
    ScriptedSession,
    client_over,
    enqueued,
    job_status,
    recorded_node_info,
    reply,
    statuses_in_turn,
    stripped,
)
from tests.support.primer import REPO, pinned_package, read_pinned_surface
from tests.support.ui import load_fixture

SRC = REPO / "src" / "comfy_opt"
TESTS = REPO / "tests"


def test_the_primer_table_yields_a_surface_to_check_against() -> None:
    # Guards the oracle: an unparsable table would make every other test here vacuous.
    surface = read_pinned_surface()

    assert ("create_workflow", "node_info") in surface.pairs
    assert ("enqueue_workflow", "enqueue") in surface.pairs
    assert ("queue", "status") in surface.pairs
    assert ("get_workflow", "strip") in surface.pairs
    assert surface.retired
    assert "enqueue_workflow" not in surface.retired


def test_every_call_the_facade_makes_is_a_tool_and_action_on_the_pinned_surface() -> None:
    session = ScriptedSession(
        {
            **recorded_node_info(),
            ENQUEUE: lambda _a: reply(enqueued("p-1")),
            QUEUE_STATUS: statuses_in_turn(job_status(done=True, status_str="success")),
            STRIP: lambda _a: stripped("Stripped to 1 nodes", {"1": {"class_type": "X"}}),
        }
    )
    with client_over(session) as client:
        client.node_catalog(["KSampler"])
        client.raw_node_info("KSampler")
        prompt_id = client.submit({"1": {"class_type": "X", "inputs": {}}})
        client.await_completion(prompt_id, timeout_s=5, poll_s=0)
        client.strip_workflow(load_fixture("t2i_ui.json"))

    surface = read_pinned_surface()
    named = {(name, arguments.get("action")) for name, arguments in session.calls}
    assert named, "the facade made no calls"
    assert named <= surface.pairs


def test_retired_tool_names_appear_in_neither_source_nor_tests() -> None:
    retired = read_pinned_surface().retired
    pattern = re.compile(rf"\b({'|'.join(sorted(retired))})\b")

    offenders = {
        f"{path.relative_to(REPO)}: {match.group(1)}"
        for root in (SRC, TESTS)
        for path in root.rglob("*.py")
        for match in pattern.finditer(path.read_text())
    }

    assert offenders == set()


def test_only_the_facade_names_the_servers_tools() -> None:
    tools = read_pinned_surface().tools

    offenders = {
        f"{path.relative_to(REPO)}: {node.value!r}"
        for path in SRC.rglob("*.py")
        if path.name != "comfy_client.py"
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in tools
    }

    assert offenders == set()


def test_the_server_is_launched_at_the_version_adr_0008_pins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launched: list[StdioServerParameters] = []

    @asynccontextmanager
    async def refuse_to_connect(params: StdioServerParameters) -> AsyncIterator[Any]:
        launched.append(params)
        raise OSError("stop before connecting")
        yield  # pragma: no cover

    monkeypatch.setattr(comfy_client, "stdio_client", refuse_to_connect)

    with (
        ComfyClient.connect("http://localhost:8188") as client,
        pytest.raises(ComfyUnreachableError),
    ):
        client.node_catalog(["KSampler"])

    (params,) = launched
    assert pinned_package() in params.args
    assert (params.env or {}).get("COMFYUI_URL") == "http://localhost:8188"
