"""Equip-agents slice 3, R6 (story criterion 7): the pinned server honours each role's allow list.

Starts `comfyui-mcp@1.3.0` once per role from that role's own connection settings, exactly as
Optimus would, and reads what it offers and what it refuses. It needs the network to fetch the
package and no ComfyUI: every call it makes is answered by the server alone. Run once per merge
and log the result on the PR (`uv run pytest -m smoke tests/test_plugin_server_smoke.py`).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult

from tests.support.plugin import SURFACE, make_plugin

pytestmark = pytest.mark.smoke

ROLES = ["builder", "executor"]
DISCOVERY_TOOLS = {"list_tools", "describe_tool", "call_tool"}
UNREACHABLE_COMFYUI = "http://localhost:9"
PROXY_VARIABLES = (
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "npm_config_registry", "npm_config_cache",
)
STARTUP_SECONDS = 180
CALL_SECONDS = 30


def _settings(role: str) -> dict[str, Any]:
    [connection] = make_plugin().describe().equipment[role].connections
    return dict(connection.settings)


def _pairs(role: str) -> set[tuple[str, str]]:
    allowed = _settings(role)["env"]["COMFYUI_MCP_TOOL_ACTION_ALLOW"]
    return {(tool, action) for tool, action in (pair.split(":") for pair in allowed.split(","))}


@asynccontextmanager
async def _server(role: str) -> AsyncIterator[ClientSession]:
    """The role's server over stdio, started from its settings. The harness adds only what `npx`
    needs to fetch the package (the proxy and certificate variables) and points `COMFYUI_URL` at
    a closed port, so no ComfyUI the engineer runs can answer."""
    settings = _settings(role)
    env = {
        **{name: os.environ[name] for name in PROXY_VARIABLES if name in os.environ},
        **settings["env"],
        "COMFYUI_URL": UNREACHABLE_COMFYUI,
    }
    parameters = StdioServerParameters(command=settings["command"], args=settings["args"], env=env)
    async with stdio_client(parameters) as (read, write), ClientSession(read, write) as session:
        await asyncio.wait_for(session.initialize(), STARTUP_SECONDS)
        yield session


async def _call(session: ClientSession, tool: str, **arguments: Any) -> CallToolResult:
    return await asyncio.wait_for(session.call_tool(tool, arguments), CALL_SECONDS)


def _text(result: CallToolResult) -> str:
    return "\n".join(block.text for block in result.content if block.type == "text")


async def _observe_role(role: str) -> None:
    allowed_pairs = _pairs(role)
    allowed_tools = {tool for tool, _ in allowed_pairs}
    async with _server(role) as session:
        offered = {tool.name for tool in (await session.list_tools()).tools}

        # Tools: exactly the role's, plus the server's discovery tools.
        assert offered - DISCOVERY_TOOLS == allowed_tools, offered
        for withheld in SURFACE["never_equipped_tools"]:
            assert withheld not in offered

        # Actions: every real action of an offered tool that the role's list omits is refused
        # with the server's own refusal, before any ComfyUI call.
        for tool in sorted(allowed_tools):
            for action in SURFACE["actions"][tool]:
                if (tool, action) in allowed_pairs:
                    continue
                refused = await _call(session, tool, action=action)
                assert refused.is_error, (tool, action)
                assert f'Action "{tool}:{action}" is withheld' in _text(refused), (tool, action)

        # The second path to every tool, `call_tool`, is bounded by the same policy.
        withheld_tool = "enqueue_workflow" if role == "builder" else "create_workflow"
        withheld_action = "enqueue" if role == "builder" else "modify"
        via_catalog = await _call(
            session, "call_tool", name=withheld_tool, args={"action": withheld_action}
        )
        assert via_catalog.is_error, role

        # Skills: the role can list and read the ones its guidance names, and nothing installs.
        listing = await _call(session, "list_packs", action="skill_list")
        assert not listing.is_error
        for skill in ("comfyui-core", "troubleshooting", "model-compatibility"):
            assert skill in _text(listing), skill
        body = await _call(session, "list_packs", action="skill_read", name="comfyui-core")
        assert not body.is_error and _text(body).strip()


@pytest.mark.parametrize("role", ROLES)
def test_the_pinned_server_offers_and_refuses_what_the_role_s_allow_list_says(role: str) -> None:
    asyncio.run(_observe_role(role))
