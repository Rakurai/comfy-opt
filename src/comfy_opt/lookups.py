"""Expose two compact read-only tools. Artokun handles both lookup actions."""

import asyncio
import json
import os
from typing import Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent

server = MCPServer("comfyui", log_level="WARNING")

# Expose the accepted model_type choices of comfyui-mcp@1.3.0 in the tool schema.
ModelFolder = Literal[
    "checkpoints",
    "loras",
    "vae",
    "upscale_models",
    "controlnet",
    "embeddings",
    "clip",
    "diffusers",
    "diffusion_models",
    "gligen",
    "hypernetworks",
    "photomaker",
    "style_models",
    "text_encoders",
    "unet",
]


async def _lookup(tool: str, action: str, **options: str | bool) -> CallToolResult:
    upstream = StdioServerParameters(
        command="npx",
        args=["--offline", "-y", "comfyui-mcp@1.3.0"],
        env={
            "COMFYUI_URL": os.environ["COMFYUI_URL"],
            "COMFYUI_MCP_PANEL_AUTOINSTALL": "0",
            "COMFYUI_MCP_AUTOUPDATE": "0",
            "COMFYUI_MCP_TOOL_MODE": "full",
            "COMFYUI_MCP_TOOL_ALLOW": tool,
            "COMFYUI_MCP_TOOL_ACTION_ALLOW": f"{tool}:{action}",
        },
    )
    async with (
        asyncio.timeout(45),
        stdio_client(upstream) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        return await client.call_tool(tool, {"action": action, **options})


@server.tool()
async def node_info(node_type: str, verbose: bool = False) -> CallToolResult:
    """Inspect a node class such as KSampler. Use verbose for choices.

    For model filenames use list_local_models.
    """
    reply = await _lookup("create_workflow", "node_info", node_type=node_type, verbose=verbose)
    if reply.is_error or not reply.content:
        return reply
    block = reply.content[0]
    if not isinstance(block, TextContent):
        return reply
    if block.text.startswith("No nodes found matching"):
        hint = "Try another class or a shorter search. For filenames use list_local_models."
        return CallToolResult(content=[TextContent(type="text", text=f"{block.text}. {hint}")])
    if not block.text.startswith("{"):
        return reply
    catalog = json.loads(block.text)
    if verbose:
        if "hint" in catalog:
            return reply
        name = next((key for key in catalog if key.casefold() == node_type.casefold()), None)
        exact = {name: catalog[name]} if name else None
    else:
        exact = next(
            (n for n in catalog.get("nodes", []) if n["name"].casefold() == node_type.casefold()),
            None,
        )
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(exact or catalog, separators=(",", ":")))]
    )


@server.tool()
async def list_local_models(folder: ModelFolder = "checkpoints") -> CallToolResult:
    """List installed model filenames by folder. Use node_info for node classes."""
    return await _lookup("list_local_models", "list", model_type=folder)


if __name__ == "__main__":
    server.run()
