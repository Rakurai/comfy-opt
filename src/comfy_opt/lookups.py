"""Expose two compact read-only tools. Artokun handles both lookup actions."""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

import anyio
from anyio.abc import TaskStatus
from mcp import Client, ConnectionClosedError, StdioServerParameters
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

TIMEOUT = 45
Connect = Callable[[], Awaitable[Client]]


def _upstream() -> StdioServerParameters:
    """Allow only the two read actions of the pinned package for this project's ComfyUI."""
    return StdioServerParameters(
        command="npx",
        args=["--offline", "-y", "comfyui-mcp@1.3.0"],
        env={
            "COMFYUI_URL": os.environ["COMFYUI_URL"],
            "COMFYUI_MCP_PANEL_AUTOINSTALL": "0",
            "COMFYUI_MCP_AUTOUPDATE": "0",
            "COMFYUI_MCP_TOOL_MODE": "full",
            "COMFYUI_MCP_TOOL_ALLOW": "create_workflow,list_local_models",
            "COMFYUI_MCP_TOOL_ACTION_ALLOW": "create_workflow:node_info,list_local_models:list",
        },
    )


async def _serve(*, task_status: TaskStatus[Client]) -> None:
    # Enter and close the MCP session in the same task, independently of any request.
    async with Client(_upstream(), cache=None) as client:
        task_status.started(client)
        await anyio.sleep_forever()


@asynccontextmanager
async def _lifespan(_: MCPServer[Connect]) -> AsyncIterator[Connect]:
    lock = asyncio.Lock()
    client: Client | None = None
    async with anyio.create_task_group() as tasks:

        async def connect() -> Client:
            nonlocal client
            async with lock:
                if client is None:
                    client = await tasks.start(_serve)
                return client

        try:
            yield connect
        finally:
            tasks.cancel_scope.cancel()


server = MCPServer("comfyui", log_level="WARNING", lifespan=_lifespan)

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


async def _lookup(
    tool: str, action: str, *, ctx: Context[Connect, object], **options: str | bool
) -> CallToolResult:
    try:
        async with asyncio.timeout(TIMEOUT):
            client = await ctx.request_context.lifespan_context()
            return await client.call_tool(tool, {"action": action, **options})
    except TimeoutError as exc:
        raise ToolError("The ComfyUI lookup timed out. Availability is unknown.") from exc
    except (OSError, ConnectionClosedError, anyio.ClosedResourceError) as exc:
        raise ToolError("Lookup unavailable. Check the local Artokun installation.") from exc


@server.tool()
async def node_info(
    ctx: Context[Connect, object], node_type: str, verbose: bool = False
) -> CallToolResult:
    """Inspect a node class such as KSampler. Use verbose for choices.

    For filenames in a supported folder use list_local_models. For ipadapter or clip_vision
    files, request the loader itself (IPAdapterModelLoader, CLIPVisionLoader) with verbose.
    """
    reply = await _lookup(
        "create_workflow", "node_info", ctx=ctx, node_type=node_type, verbose=verbose, refresh=True
    )
    if not reply.content or not isinstance(reply.content[0], TextContent):
        return reply
    block = reply.content[0]
    if not reply.is_error and block.text.startswith("No nodes found matching"):
        hint = (
            "Try another class or a shorter search. For filenames use list_local_models "
            "on supported folders or node_info(verbose=true) on the loader."
        )
        return CallToolResult(content=[TextContent(type="text", text=f"{block.text}. {hint}")])
    if not block.text.startswith("{"):
        return reply
    catalog = json.loads(block.text)
    if reply.is_error:
        if catalog.get("error") == "OBJECT_INFO_AUTH":
            raise ToolError("ComfyUI denied access to node definitions. Check server access.")
        return reply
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
    data = json.dumps(exact or catalog, separators=(",", ":"))
    result = CallToolResult(content=[TextContent(type="text", text=data)])
    if exact and node_type.casefold() in ("loadimage", "imagecompositemasked"):
        result.content.append(
            TextContent(
                type="text",
                text=(
                    "For RGBA, LoadImage mask = 1 − alpha. ImageCompositeMasked keeps destination "
                    "at 0 and takes source at 1. To preserve opaque pixels with this mask, "
                    "use the original as destination and the generated image as source."
                ),
            )
        )
    return result


@server.tool()
async def list_local_models(
    ctx: Context[Connect, object], folder: ModelFolder = "checkpoints"
) -> CallToolResult:
    """List installed model filenames in one folder. Omitting folder lists checkpoints only.

    The folders are fixed. ipadapter and clip_vision are not supported. For those files call
    node_info with verbose on the actual loader, such as IPAdapterModelLoader or
    CLIPVisionLoader, and read its choices. Use node_info for node classes.
    """
    reply = await _lookup("list_local_models", "list", ctx=ctx, model_type=folder)
    if not reply.content or not isinstance(reply.content[0], TextContent):
        return reply
    text = reply.content[0].text
    # The pinned server appends suggestions for tools and folders we do not expose.
    if text.startswith(("No models in ", "The connected ComfyUI does not serve ")):
        note = text.partition("\n\n")[0]
        if folder == "clip":
            note += " Check text_encoders."
        elif folder == "unet":
            note += " Check diffusion_models."
        note += " For other folders, inspect the loader with node_info(verbose=true)."
    elif text.startswith("Could not determine which "):
        note = text.partition("\n\n")[0] + " Check that ComfyUI is running."
    else:
        return reply
    return CallToolResult(content=[TextContent(type="text", text=note)], is_error=reply.is_error)


if __name__ == "__main__":
    server.run()
