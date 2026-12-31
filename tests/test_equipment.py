"""Discovery must not give editing or generic dispatch tools to the model."""

import asyncio
import json
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, TextContent

from comfy_opt import lookups
from comfy_opt.adapter import ComfyOpt


def test_lookups_are_only_named_tools_and_templates_are_available_offline() -> None:
    entries = ComfyOpt().equipment({"comfyui_url": "http://127.0.0.1:1"})
    (templates,) = [row for row in entries if row["effect"] == "edit" and "templates" in row]
    assert {"txt2img", "img2img", "inpaint", "upscale"} <= set(templates["templates"])
    for path in templates["templates"].values():
        assert any(
            n["class_type"] == "SaveImage" for n in json.loads(Path(path).read_text()).values()
        )
    (server,) = [row["server"] for row in entries if row["effect"] == "read" and "server" in row]

    async def catalog() -> set[str]:
        async with (
            stdio_client(StdioServerParameters(**server)) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            return {entry.name for entry in (await session.list_tools()).tools}

    assert asyncio.run(catalog()) == {"node_info", "list_local_models"}


def test_exact_lookup_drops_partial_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    async def partial(tool: str, action: str, **options: object) -> CallToolResult:
        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=json.dumps(
                        {
                            "nodes": [
                                {"name": "KSamplerAdvanced"},
                                {"name": "KSampler", "output_types": ["LATENT"]},
                            ]
                        }
                    ),
                )
            ]
        )

    monkeypatch.setattr(lookups, "_lookup", partial)
    reply = asyncio.run(lookups.node_info("KSampler"))
    block = reply.content[0]
    assert isinstance(block, TextContent)
    assert json.loads(block.text) == {"name": "KSampler", "output_types": ["LATENT"]}


def test_verbose_choices_and_partial_search(monkeypatch: pytest.MonkeyPatch) -> None:
    sampler = {"input": {"required": {"scheduler": [["normal", "karras"]]}}}
    catalog = {"KSamplerAdvanced": {}, "KSampler": sampler}

    async def lookup(tool: str, action: str, **options: object) -> CallToolResult:
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(catalog))])

    monkeypatch.setattr(lookups, "_lookup", lookup)
    for name, expected in (("ksampler", {"KSampler": sampler}), ("sampler", catalog)):
        block = asyncio.run(lookups.node_info(name, verbose=True)).content[0]
        assert isinstance(block, TextContent)
        assert json.loads(block.text) == expected


def test_missing_class_directs_filename_queries_to_model_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def missing(tool: str, action: str, **options: object) -> CallToolResult:
        text = 'No nodes found matching "model.safetensors"'
        return CallToolResult(content=[TextContent(type="text", text=text)])

    monkeypatch.setattr(lookups, "_lookup", missing)
    block = asyncio.run(lookups.node_info("model.safetensors")).content[0]
    assert isinstance(block, TextContent)
    assert "model.safetensors" in block.text and "list_local_models" in block.text
