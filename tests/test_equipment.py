"""Discovery must not give editing or generic dispatch tools to the model."""

import asyncio
import json
from pathlib import Path

import pytest
from mcp import Client, ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, TextContent

from comfy_opt import lookups
from comfy_opt.adapter import ComfyOpt


@pytest.mark.parametrize("gallery", [True, False])
def test_lookups_are_only_named_tools_and_templates_are_available_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gallery: bool
) -> None:
    for name in ("comfy", "comfy-mcp"):
        (tmp_path / name).touch(mode=0o700)
    monkeypatch.setenv("COMFY_OPT_COMFY_MCP", str(tmp_path / "comfy-mcp"))
    monkeypatch.setenv("COMFY_OPT_TEMPLATES", str(tmp_path))
    if gallery:
        (tmp_path / "index.json").write_text("[{}]")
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

    expected = {"node_info", "list_local_models", "read_guide"}
    if gallery:
        expected.update({"search_templates", "inspect_template"})
    assert asyncio.run(catalog()) == expected
    assert set(server["env"]["COMFY_OPT_RESOURCE_TOOLS"].split(",")) == expected
    assert ("search_templates" in entries[0]["guidance"]) == gallery


async def _node_info(node_type: str, verbose: bool = False) -> CallToolResult:
    async with Client(lookups.server) as client:
        return await client.call_tool("node_info", {"node_type": node_type, "verbose": verbose})


def test_exact_lookup_drops_partial_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    async def partial(tool: str, action: str, **options: object) -> CallToolResult:
        if options.get("verbose"):
            return CallToolResult(
                content=[TextContent(type="text", text='{"KSampler":{"output_node":false}}')]
            )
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
    reply = asyncio.run(_node_info("KSampler"))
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
        block = asyncio.run(_node_info(name, verbose=True)).content[0]
        assert isinstance(block, TextContent)
        assert json.loads(block.text) == expected


def test_missing_class_directs_filename_queries_to_model_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def missing(tool: str, action: str, **options: object) -> CallToolResult:
        text = 'No nodes found matching "model.safetensors"'
        return CallToolResult(content=[TextContent(type="text", text=text)])

    monkeypatch.setattr(lookups, "_lookup", missing)
    block = asyncio.run(_node_info("model.safetensors")).content[0]
    assert isinstance(block, TextContent)
    assert "model.safetensors" in block.text and "list_local_models" in block.text


def test_checkpoint_choice_only_reaches_new_assignments(monkeypatch: pytest.MonkeyPatch) -> None:
    name = "studio/portrait.safetensors"
    monkeypatch.setenv("COMFY_OPT_TXT2IMG_CHECKPOINT", name)
    entries = ComfyOpt().equipment({})
    (start,) = [entry.pop("new_workflow") for entry in entries if "new_workflow" in entry]
    assert name in start and name not in json.dumps(entries)
    monkeypatch.delenv("COMFY_OPT_TXT2IMG_CHECKPOINT")
    assert name not in json.dumps(ComfyOpt().equipment({}))


def test_composite_example_keeps_opaque_pixels_and_replaces_transparency() -> None:
    from PIL import Image

    (plugin,) = [row["skill"] for row in ComfyOpt().equipment({}) if "skill" in row]
    skill = (Path(plugin) / "skills" / "image-inputs" / "SKILL.md").read_text()
    node = json.loads(skill.split("```json")[1].split("```")[0])
    assert node["class_type"] == "ImageCompositeMasked"
    inputs = node["inputs"]
    assert (inputs["x"], inputs["y"]) == (0, 0)
    assert inputs["resize_source"] is False
    # LoadImage returns inverse alpha. Pixel zero is opaque.
    outputs = {("12", 0): bytes([10, 20]), ("12", 1): bytes([0, 255]), ("9", 0): bytes([80, 90])}

    def image(name: str) -> Image.Image:
        source, index = node["inputs"][name]
        return Image.frombytes("L", (2, 1), outputs[source, index])

    # ImageCompositeMasked takes source at one and destination at zero.
    result = Image.composite(image("source"), image("destination"), image("mask"))
    assert result.tobytes() == bytes([10, 90])
