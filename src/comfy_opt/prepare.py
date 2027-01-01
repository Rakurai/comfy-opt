"""Capture once for review. The executable always wins over layout."""

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from jsonpointer import JsonPointer
from loam.adapter import Basis, Companion, Context, Object, Prepared
from loam.paths import project_path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from PIL import Image

from comfy_opt.shared import IMAGE_LOADERS, SharedMedia, frozen_loader_conflict
from comfy_opt.sources import eligible_sources
from comfy_opt.validate import links, object_info, resources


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
        raise SourceProblem(" ".join(blocks) or "No conversion returned")
    warnings.extend(blocks[:-1])
    converted: Object = json.loads(blocks[-1])
    return converted


async def _convert_saved(layout: Object, url: str, warnings: list[str]) -> Object:
    """Keep large widget integers exact through Artokun's JavaScript number boundary."""
    integers: dict[str, int] = {}

    def protect(value: Any, widget: bool = False) -> Any:
        if isinstance(value, dict):
            return {
                k: protect(v, widget or k in ("widgets_values", "capturedWidgetValues"))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [protect(v, widget) for v in value]
        if widget and type(value) is int and abs(value) >= 2**53:
            token = uuid4().hex
            integers[token] = value
            return token
        return value

    def restore(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: restore(v) for k, v in value.items()}
        if isinstance(value, list):
            return [restore(v) for v in value]
        return integers.get(value, value) if isinstance(value, str) else value

    graph = await convert(protect(layout), url, warnings)
    if integers:
        graph = restore(graph)
    return graph


class SourceProblem(ValueError):
    """Expected conversion or input issue suitable for the source field."""


def discover(
    graph: Object, parent: Object, old: Object, result: Prepared, media: SharedMedia
) -> None:
    previous = {r["path"]: r for r in old.get("randomness", [])}
    sources: list[Object] = []
    images: dict[str, str] = {}
    originals: dict[str, tuple[str, object, Path | None]] = {}
    for node_id, node in graph.items():
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("class_type"), str)
            or not isinstance(node.get("inputs"), dict)
        ):
            raise SourceProblem(f"Node {node_id} requires class_type and inputs")
        kind = node["class_type"]
        inputs = node["inputs"]
        before = parent.get(node_id, {})
        if kind == "SaveImage" and str(inputs.get("filename_prefix", "")).startswith("Trellis/"):
            inputs["filename_prefix"] = before.get("inputs", {}).get("filename_prefix", "ComfyUI")
        if kind in IMAGE_LOADERS:
            binding = old.get("images", {}).get(node_id, node_id)
            images[node_id] = binding
            name = inputs.get("image")
            try:
                image = media.resolve(name) if isinstance(name, str) else None
            except ValueError:
                image = None
            previous_node, previous_name, previous_image = originals.setdefault(
                binding, (node_id, name, image)
            )
            if previous_image != image or (image is None and previous_name != name):
                raise SourceProblem(
                    f"Loaders {previous_node} ({previous_name!r}) and {node_id} ({name!r}) "
                    f"conflict on binding {binding!r}. Use one photo or separate bindings."
                )
            if image is not None:
                if before.get("class_type") == kind and before["inputs"].get("image") != name:
                    result.warnings.append(
                        f"{kind} node {node_id} changed to {name!r}. Check input {binding!r}."
                    )
                continue
            issue = f"Assign a file to input {binding!r} for {kind} node {node_id} ({name!r})."
            result.unresolved.append(dict(field=f"inputs.{binding}", message=issue))
    result.inputs.update({key: path for key, (_, _, path) in originals.items() if path is not None})
    blockers: list[str] = []
    for path, value in eligible_sources(graph, blockers).items():
        node_id = JsonPointer(path).parts[0]
        kind = graph[node_id]["class_type"]
        inherited = (
            previous.get(path) if parent.get(node_id, {}).get("class_type") == kind else None
        )
        if not inherited:
            result.unresolved.append(
                dict(
                    field=f"controls.randomness.{len(sources)}.policy",
                    message=f"Confirm {kind} {path} variation policy",
                )
            )
        sources.append(
            dict(path=path, policy=(inherited or {}).get("policy", "fixed"), start=value)
        )
    if blockers:
        raise SourceProblem(". ".join(blockers))
    result.controls = dict(randomness=sources, frozen=old.get("frozen", []), images=images)


async def prepare(ctx: Context, source: Path, basis: Basis | None = None) -> Prepared:
    result = Prepared(None)
    folder = ctx.write_paths[0]
    folder.mkdir(parents=True, exist_ok=True)
    layout = None
    try:
        if source.is_dir():
            # The selected directory may also be an explicitly granted external source.
            root = ctx.project_root if source.is_relative_to(ctx.project_root) else source
            source = project_path(root, (source / "workflow.json").relative_to(root).as_posix())
        media = SharedMedia(ctx.project_root, ctx.settings)
        if source.suffix.lower() == ".png":
            media.loader(source)
            with Image.open(source) as image:
                if not image.info.get("prompt"):
                    raise SourceProblem("Preview lacks the submitted prompt metadata")
                graph = json.loads(image.info["prompt"])
                if image.info.get("workflow"):
                    layout = json.loads(image.info["workflow"])
            result.companions.append(Companion("reference_image", source, shared=True))
        else:
            graph = json.loads(source.read_text())
            if isinstance(graph, dict) and isinstance(graph.get("nodes"), list):
                layout = graph
                graph = await _convert_saved(
                    layout,
                    ctx.settings.get("comfyui_url", "http://127.0.0.1:8188"),
                    result.warnings,
                )
        if not isinstance(graph, dict) or not graph:
            raise SourceProblem("Expected a non-empty API graph")
        if layout and not isinstance(layout, dict):
            raise SourceProblem("Invalid workflow metadata")
        if layout:
            write(folder / "layout.json", layout)
            result.companions.append(Companion("layout", folder / "layout.json"))
        parent = json.loads(basis.artifact.read_text()) if basis else {}
        await asyncio.to_thread(
            discover, graph, parent, basis.controls if basis else {}, result, media
        )
        info, reason = await object_info(ctx.settings.get("comfyui_url", "http://127.0.0.1:8188"))
        bad_links, cycles = links(graph, info)
        result.warnings.extend(d.message for d in bad_links + cycles)
        if info is None:
            result.warnings.append(f"Installed node checks deferred: {reason}")
        else:
            result.warnings.extend(
                d.message
                for d in resources(ctx, graph, info, parent, set(result.controls["images"]))
            )
        write(folder / "workflow.json", graph)
        result.artifact = folder / "workflow.json"
    except (ValueError, OSError) as error:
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
    warnings: list[str] = []
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=15) as client:
        media = SharedMedia(ctx.project_root, ctx.settings)
        values = await asyncio.to_thread(
            media.bindings, graph, controls.get("images", {}), ctx.inputs
        )
        for node, filename in values.items():
            if path := frozen_loader_conflict(graph, controls, node, filename):
                warnings.append(
                    f"Frozen {path} differs from the bound filename. "
                    "The copy uses the bound photo. Restore the frozen value to publish."
                )
            graph[node]["inputs"]["image"] = filename
        defs = (await client.get("/object_info")).raise_for_status().json()
    nodes: dict[str, Object] = {}
    links: list[list[Any]] = []
    positions = {key: i + 1 for i, key in enumerate(graph)}
    if all(key.isdecimal() for key in graph):
        positions = {key: int(key) for key in graph}
    routed = False
    # Keep the proposed draw start when it differs from the graph's original literal.
    for control in controls.get("randomness", []):
        parts = JsonPointer(control["path"]).parts
        if len(parts) == 3 and parts[0] in graph:
            args = graph[parts[0]]["inputs"]
            if type(args.get(parts[2])) is int:
                args[parts[2]] = control["start"]
    for i, (key, row) in enumerate(graph.items()):
        kind = row["class_type"]
        if kind not in defs:
            raise SourceProblem(f"Node {key}: {kind} is not installed")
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
