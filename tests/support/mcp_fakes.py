"""A scripted MCP session shaped from the pinned server's documented tool results.

Each handler answers one (tool, action) pair with the text blocks the real tool returns. A call
nothing scripts comes back as a tool error, so a facade that names a retired tool or an
unscripted action fails loudly instead of receiving a plausible answer.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from mcp.types import CallToolResult, TextContent

from comfy_opt.comfy_client import ComfyClient, McpSession
from tests.support.ui import load_fixture


@dataclass(frozen=True)
class Reply:
    """One tool result: its text blocks, and whether the server flagged it as an error."""

    blocks: tuple[str, ...]
    is_error: bool = False


def reply(*blocks: str, is_error: bool = False) -> Reply:
    return Reply(tuple(blocks), is_error)


Handler = Callable[[dict[str, Any]], Reply]


class ScriptedSession:
    def __init__(self, handlers: Mapping[tuple[str, str], Handler]) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.closed = False
        self._handlers = dict(handlers)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        self.calls.append((name, arguments))
        handler = self._handlers.get((name, str(arguments.get("action"))))
        result = (
            handler(arguments)
            if handler is not None
            else reply(f"unscripted call {name} {arguments.get('action')}", is_error=True)
        )
        return CallToolResult(
            content=[TextContent(type="text", text=block) for block in result.blocks],
            isError=result.is_error,
        )


def client_over(session: ScriptedSession) -> ComfyClient:
    @asynccontextmanager
    async def open_session() -> AsyncIterator[McpSession]:
        try:
            yield session
        finally:
            session.closed = True

    return ComfyClient(open_session)


NODE_INFO = ("create_workflow", "node_info")


def node_info_replying(text: str, *, is_error: bool = False) -> dict[tuple[str, str], Handler]:
    return {NODE_INFO: lambda _args: reply(text, is_error=is_error)}


def recorded_node_info() -> dict[tuple[str, str], Handler]:
    """Replays `fixtures/node_info_pinned.json`: a call must repeat a recorded call exactly."""
    calls = load_fixture("node_info_pinned.json")["calls"]
    recorded = {call["arguments"]["node_type"]: call for call in calls}

    def answer(arguments: dict[str, Any]) -> Reply:
        call = recorded.get(arguments.get("node_type", ""))
        if call is None or call["arguments"] != arguments:
            return reply(f"no recorded response for {arguments}", is_error=True)
        return reply(call["text"])

    return {NODE_INFO: answer}


def raw_entry_map(*entries: Mapping[str, Any]) -> str:
    """The text of a verbose `node_info` answer: raw definitions keyed by node name."""
    return json.dumps({e["name"]: e for e in entries}, indent=2)


def capped_listing(names: list[str]) -> str:
    """The text `node_info` returns when more than 20 node types match the filter."""
    nodes = [
        {"name": n, "display_name": n, "category": "test", "description": ""} for n in names
    ]
    return json.dumps(
        {"count": len(nodes), "nodes": nodes, "hint": "Use a more specific node_type filter"},
        indent=2,
    )


ENQUEUE = ("enqueue_workflow", "enqueue")
QUEUE_STATUS = ("queue", "status")
STRIP = ("get_workflow", "strip")


def enqueued(prompt_id: str, **extra: Any) -> str:
    """The text of a successful `enqueue_workflow` `enqueue`; `extra` adds fields such as
    `rejected_outputs`."""
    return json.dumps(
        {"status": "enqueued", "prompt_id": prompt_id, "queue_remaining": 1, **extra}, indent=2
    )


def job_status(**fields: Any) -> str:
    """The text of `queue` `status`: running, pending and done booleans plus optional fields."""
    return json.dumps({"running": False, "pending": False, "done": False, **fields}, indent=2)


def statuses_in_turn(*texts: str) -> Handler:
    """Answers successive `queue` `status` calls with `texts` in order; the last one repeats."""
    remaining = list(texts)

    def answer(_arguments: dict[str, Any]) -> Reply:
        return reply(remaining.pop(0) if len(remaining) > 1 else remaining[0])

    return answer


def stripped(summary: str, graph: Mapping[str, Any]) -> Reply:
    """`get_workflow` `strip`: a summary block, then the API graph as JSON in a second block."""
    return reply(summary, json.dumps(graph, indent=2))
