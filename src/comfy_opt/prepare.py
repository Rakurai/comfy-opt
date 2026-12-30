"""Capture once for review. The executable always wins over layout."""

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

import httpx
from loam.adapter import Basis, Companion, Context, Object, Prepared
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from PIL import Image

from comfy_opt.validate import validate_links, validate_object_info, validate_resources


def write(path: Path, data: Object) -> None:
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


async def convert(layout: Object, url: str, warnings: list[str]) -> Object:
    server = StdioServerParameters(
        command="npx",
        args=["--offline", "-y", "comfyui-mcp@1.3.0"],
        env={
            "COMFYUI_URL": url,
            "COMFYUI_MCP_PANEL_AUTOINSTALL": "0",
            "COMFYUI_MCP_AUTOUPDATE": "0",
            "COMFYUI_MCP_TOOL_ALLOW": "get_workflow",
            "COMFYUI_MCP_TOOL_ACTION_ALLOW": "get_workflow:strip",
        },
    )
    async with asyncio.timeout(45), stdio_client(server) as streams, ClientSession(*streams) as s:
        await s.initialize()
        r = await s.call_tool("get_workflow", {"action": "strip", "graph": layout, "format": "api"})
        blocks = [x.text for x in r.content if isinstance(x, TextContent)]
    if r.is_error or not blocks:
        raise ValueError(" ".join(blocks) or "No conversion returned")
    warnings.extend(blocks[:-1])
    return dict(json.loads(blocks[-1]))


def pointer(node: str, key: str) -> str:
    return f"/{node}/inputs/{key}"


def discover(
    graph: Object, parent: Object, old: Object, result: Prepared, settings: Object
) -> None:
    previous = {r["path"]: r for r in old.get("randomness", [])}
    sources: dict[str, Object] = {}
    images: dict[str, str] = {}
    for node_id, node in graph.items():
        kind = node["class_type"]
        inputs = node["inputs"]
        before = parent.get(node_id, {})
        if kind == "SaveImage" and str(inputs.get("filename_prefix", "")).startswith("Trellis/"):
            inputs["filename_prefix"] = before.get("inputs", {}).get("filename_prefix", "ComfyUI")
        if kind == "LoadImage" and settings.get("input_dir"):
            key = old.get("images", {}).get(node_id, node_id)
            images[node_id] = key
            if isinstance(inputs.get("image"), str):
                image = Path(settings["input_dir"]) / inputs["image"]
                if image.is_file():
                    result.inputs[key] = image
                else:
                    result.warnings.append(f"Node {node_id} needs {image}")
        for key in ("seed", "noise_seed"):
            if key not in inputs:
                continue
            path = pointer(node_id, key)
            value = inputs[key]
            if isinstance(value, list):
                linked = graph.get(str(value[0]), {})
                if linked.get("class_type") in ("PrimitiveInt", "PrimitiveNode", "INTConstant"):
                    path = pointer(str(value[0]), "value")
                    value = linked["inputs"].get("value")
            if type(value) is not int:
                result.unresolved.append(
                    dict(field=path, message="Confirm linked randomness source")
                )
                continue
            if path in sources:
                continue
            inherited = previous.get(path) if before.get("class_type") == kind else None
            if not inherited:
                if kind not in {"KSampler", "KSamplerAdvanced", "RandomNoise", "SamplerCustom"}:
                    result.warnings.append(
                        f"Node {node_id} ({kind}) confirm {key} controls randomness."
                    )
                result.unresolved.append(
                    dict(
                        field=f"controls.randomness.{len(sources)}.policy",
                        message=f"Confirm {kind} {path} variation policy",
                    )
                )
            sources[path] = dict(
                path=path, policy=(inherited or {}).get("policy", "fixed"), start=value
            )
    result.controls = dict(
        randomness=list(sources.values()), frozen=old.get("frozen", []), images=images
    )


async def prepare(ctx: Context, source: Path, basis: Basis | None = None) -> Prepared:
    result = Prepared(None)
    folder = ctx.write_paths[0]
    folder.mkdir(parents=True, exist_ok=True)
    layout = None
    if source.is_dir():
        source = source / "workflow.json"
    try:
        if source.suffix.lower() == ".png":
            with Image.open(source) as image:
                if not image.info.get("prompt"):
                    raise ValueError("Preview lacks the submitted prompt metadata")
                graph = json.loads(image.info["prompt"])
                if image.info.get("workflow"):
                    layout = json.loads(image.info["workflow"])
            image_path = folder / "reference.png"
            shutil.copyfile(source, image_path)
            result.companions.append(Companion("reference_image", image_path))
        else:
            graph = json.loads(source.read_text())
            if isinstance(graph, dict) and isinstance(graph.get("nodes"), list):
                layout = graph
                graph = await convert(
                    layout,
                    ctx.settings.get("comfyui_url", "http://127.0.0.1:8188"),
                    result.warnings,
                )
        if not isinstance(graph, dict) or not graph:
            raise ValueError("Expected a non-empty API graph")
        if layout:
            write(folder / "layout.json", layout)
            result.companions.append(Companion("layout", folder / "layout.json"))
        parent = json.loads(basis.artifact.read_text()) if basis else {}
        discover(graph, parent, basis.controls if basis else {}, result, ctx.settings)
        info, reason = await validate_object_info(
            ctx.settings.get("comfyui_url", "http://127.0.0.1:8188")
        )
        links, cycles = validate_links(graph, info)
        result.warnings.extend(d.message for d in links + cycles)
        if info is None:
            result.warnings.append(f"Installed node checks deferred: {reason}")
        else:
            result.warnings.extend(
                d.message
                for d in validate_resources(
                    ctx, graph, info, parent, set(result.controls["images"])
                )
            )
        write(folder / "workflow.json", graph)
        result.artifact = folder / "workflow.json"
    except Exception as error:
        result.unresolved.append(dict(field="source.path", message=str(error)))
    return result


async def editable_copy(
    ctx: Context, artifact: Path, companions: list[Companion], controls: Object
) -> list[str]:
    dest = ctx.write_paths[0]
    graph = json.loads(artifact.read_text())
    saved: Object = next(
        (json.loads(c.path.read_text()) for c in companions if c.role == "layout"), {}
    )
    old = {str(n["id"]): n for n in saved.get("nodes", [])}
    url = ctx.settings.get("comfyui_url", "http://127.0.0.1:8188")
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=15) as client:
        defs = (await client.get("/object_info")).raise_for_status().json()
    nodes: dict[str, Object] = {}
    links: list[list[Any]] = []
    warnings = []
    positions = {key: i + 1 for i, key in enumerate(graph)}
    if all(key.isdecimal() for key in graph):
        positions = {key: int(key) for key in graph}
    routed = False
    # Keep the proposed draw start when it differs from the graph's original literal.
    for control in controls.get("randomness", []):
        parts = control["path"].split("/")
        if len(parts) == 4 and parts[1] in graph:
            args = graph[parts[1]]["inputs"]
            if type(args.get(parts[3])) is int:
                args[parts[3]] = control["start"]
    for i, (key, row) in enumerate(graph.items()):
        kind = row["class_type"]
        if kind not in defs:
            raise ValueError(f"Node {key}: {kind} is not installed")
        definition = defs[kind]
        inputs = row["inputs"]
        if kind == "SaveImage" and not isinstance(inputs.get("filename_prefix"), list):
            inputs["filename_prefix"] = f"Trellis/{dest.stem}/preview"
            routed = True
        elif definition.get("output_node"):
            warnings.append(f"Node {key} ({kind}) has no routable SaveImage prefix.")
        ui = old.get(key, {})
        sockets: list[Object] = []
        widgets: list[Any] = []
        for name, spec in {
            **definition["input"].get("required", {}),
            **definition["input"].get("optional", {}),
        }.items():
            typ = spec[0]
            opts = spec[1] if len(spec) > 1 else {}
            val = inputs.get(name, opts.get("default"))
            connected = isinstance(val, list) and len(val) == 2 and str(val[0]) in graph
            widget = (
                isinstance(typ, list) or typ in ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")
            ) and not opts.get("forceInput")
            if widget:
                widgets.append(opts.get("default") if connected else val)
                if opts.get("control_after_generate"):
                    widgets.append("fixed")
                if not connected:
                    continue
            socket = dict(name=name, type="COMBO" if isinstance(typ, list) else typ, link=None)
            if widget:
                socket["widget"] = {"name": name}
            if connected:
                link = len(links) + 1
                links.append(
                    [
                        link,
                        positions[str(val[0])],
                        val[1],
                        positions[key],
                        len(sockets),
                        socket["type"],
                    ]
                )
                socket["link"] = link
            sockets.append(socket)
        outputs = [
            dict(name=n, type=t, links=[], slot_index=j)
            for j, (n, t) in enumerate(
                zip(definition["output_name"], definition["output"], strict=False)
            )
        ]
        nodes[key] = dict(
            id=positions[key],
            type=kind,
            pos=ui.get("pos", [(i % 4) * 400, (i // 4) * 420]),
            size=ui.get("size", [350, 310]),
            flags={},
            order=i,
            mode=0,
            inputs=sockets,
            outputs=outputs,
            properties={"Node name for S&R": kind},
            widgets_values=widgets,
        )
    lookup = {v["id"]: v for v in nodes.values()}
    for link, src, slot, *_ in links:
        lookup[src]["outputs"][slot]["links"].append(link)
    if not routed:
        warnings.append("No routable SaveImage node. Workspace previews unavailable.")
    dest.parent.mkdir(exist_ok=True, parents=True)
    write(
        dest,
        dict(
            last_node_id=max(positions.values()),
            last_link_id=len(links),
            nodes=list(nodes.values()),
            links=links,
            groups=[],
            config={},
            extra={},
            version=0.4,
        ),
    )
    return warnings
