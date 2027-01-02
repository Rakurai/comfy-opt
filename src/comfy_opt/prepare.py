"""Capture once for review. The executable always wins over layout."""

import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from jsonpointer import JsonPointer
from loam.adapter import Basis, Companion, Context, Object, Prepared
from loam.media import workflow_bytes
from loam.paths import project_path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from PIL import Image

from comfy_opt.shared import (
    LOADER_KINDS,
    LOADER_WIDGETS,
    SAVER_KINDS,
    SharedMedia,
    binding_map,
    frozen_loader_conflict,
    media_controls,
    verify_bindings,
)
from comfy_opt.sources import eligible_sources
from comfy_opt.validate import (
    _controls_shape,
    disconnected_inputs,
    object_info,
    resources,
    seed_checks,
    writer_problem,
)
from comfy_opt.validate import links as check_links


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

    widget_fields = {"widgets_values", "widgets_values_named", "capturedWidgetValues"}

    def protect(value: Any, widget: bool = False) -> Any:
        if isinstance(value, dict):
            return {k: protect(v, widget or k in widget_fields) for k, v in value.items()}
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

    converted_layout = protect(layout)
    for index, row in enumerate(converted_layout["nodes"]):
        if not isinstance(row, dict):
            raise SourceProblem(f"Expected a node object at nodes[{index}].")
        # Artokun accepts a name-keyed widgets_values but ignores widgets_values_named.
        if not row.get("widgets_values") and isinstance(row.get("widgets_values_named"), dict):
            row["widgets_values"] = row["widgets_values_named"]
    graph = await convert(converted_layout, url, warnings)
    if integers:
        graph = restore(graph)
    _check_movie_conversion(layout, graph)
    return graph


def _check_movie_conversion(layout: Object, graph: Object) -> None:
    """Require actual saved choices and links to survive native UI conversion."""
    for row in layout["nodes"]:
        kind = row.get("type")
        video_loader = LOADER_KINDS.get(kind) == "video"
        if not video_loader and kind not in ("Video Slice", "SaveVideo"):
            continue
        node = str(row["id"])
        target = graph.get(node, {})
        args = target.get("inputs", {})
        widgets = row.get("widgets_values", [])
        message = f"Node {node} ({kind}) lost settings during conversion. Review the API graph."
        if target.get("class_type") != kind or not isinstance(widgets, list):
            raise SourceProblem(message)
        if video_loader:
            if not widgets or not isinstance(widgets[0], str):
                raise SourceProblem(message)
            # Conversion can replace picker entries absent from a stale server list.
            args[LOADER_WIDGETS[kind]] = widgets[0]
        if kind == "Video Slice":
            for index, key in enumerate(("start_time", "duration", "strict_duration")):
                if len(widgets) <= index or args.get(key) != widgets[index]:
                    raise SourceProblem(message)
        if kind == "SaveVideo":
            # Installed ComfyUI also appends the fifth legacy codec widget.
            if widgets[1:] not in (
                ["mp4", "h264"],
                ["mp4", "h264", "auto"],
                ["mp4", "h264", "auto", "auto"],
            ):
                raise SourceProblem(message)
            # Artokun emits the hidden legacy default beside explicit dynamic widgets.
            if args.pop("codec", "auto") != "auto":
                raise SourceProblem(message)
            for key, val in zip(
                ("filename_prefix", "format", "format.codec", "format.codec.encoding"),
                widgets,
                strict=False,
            ):
                if key in args and args[key] != val:
                    raise SourceProblem(message)
                args[key] = val
        if not video_loader:
            links = [
                link
                for link in layout.get("links", [])
                if isinstance(link, list)
                and len(link) >= 5
                and str(link[3]) == node
                and link[4] == 0
            ]
            if len(links) != 1 or args.get("video") != [str(links[0][1]), links[0][2]]:
                raise SourceProblem(message)


class SourceProblem(ValueError):
    """Expected conversion or input issue suitable for the source field."""


def discover(
    graph: Object, parent: Object, old: Object, result: Prepared, media: SharedMedia
) -> None:
    prior_bindings = binding_map(old)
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
        if kind in SAVER_KINDS and str(inputs.get("filename_prefix", "")).startswith("Trellis/"):
            inputs["filename_prefix"] = before.get("inputs", {}).get("filename_prefix", "ComfyUI")
        if kind in LOADER_WIDGETS:
            widget = LOADER_WIDGETS[kind]
            binding = (
                prior_bindings.get(node_id, node_id)
                if LOADER_WIDGETS.get(before.get("class_type")) == widget
                else node_id
            )
            images[node_id] = binding
            name = inputs.get(widget)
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
                if before.get("class_type") == kind and before["inputs"].get(widget) != name:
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
    result.controls = dict(
        randomness=sources, frozen=old.get("frozen", []), **media_controls(graph, images)
    )


def _workflow(path: Path) -> Object:
    try:
        data = workflow_bytes(path)
    except ValueError as exc:
        raise SourceProblem(
            "Select a saved workflow JSON or a PNG with prompt metadata. Bind movies as inputs."
        ) from exc
    graph: Object = json.loads(data)
    return graph


def _read_source(
    source: Path, media: SharedMedia, result: Prepared
) -> tuple[Object, Object | None]:
    if source.is_dir():
        source = project_path(source, "workflow.json")
    if source.suffix.lower() != ".png":
        return _workflow(source), None
    media.loader(source)
    with Image.open(source, formats=["PNG"]) as image:
        if not image.info.get("prompt"):
            raise SourceProblem("Preview lacks the submitted prompt metadata")
        graph = json.loads(image.info["prompt"])
        layout = json.loads(image.info["workflow"]) if image.info.get("workflow") else None
    result.companions.append(Companion("reference_image", source, shared=True))
    return graph, layout


async def prepare(ctx: Context, source: Path, basis: Basis | None = None) -> Prepared:
    result = Prepared(None)
    folder = ctx.write_paths[0]
    folder.mkdir(parents=True, exist_ok=True)
    try:
        media = await asyncio.to_thread(SharedMedia, ctx.project_root, ctx.settings)
        graph, layout = await asyncio.to_thread(_read_source, source, media, result)
        if (
            not result.companions
            and isinstance(graph, dict)
            and isinstance(graph.get("nodes"), list)
        ):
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
        parent = await asyncio.to_thread(_workflow, basis.artifact) if basis else {}
        await asyncio.to_thread(
            discover, graph, parent, basis.controls if basis else {}, result, media
        )
        info, reason = await object_info(ctx.settings.get("comfyui_url", "http://127.0.0.1:8188"))
        bad_links, cycles = check_links(graph, info)
        result.warnings.extend(d.message for d in bad_links + cycles)
        if not (bad_links or cycles):
            result.warnings.extend(disconnected_inputs(graph, result.controls, result.inputs))
        if info is None:
            result.warnings.append(f"Installed node checks deferred: {reason}")
        else:
            result.warnings.extend(
                d.message
                for d in resources(ctx, graph, info, parent, set(binding_map(result.controls)))
            )
            if external := _external_service_warning(graph, info):
                result.warnings.append(external)
        write(folder / "workflow.json", graph)
        result.artifact = folder / "workflow.json"
    except (ValueError, OSError) as error:
        result.unresolved.append(dict(field="source.path", message=str(error)))
    return result


def _external_service_warning(graph: Object, info: Object) -> str | None:
    """Name installed API nodes once, because they can send workflow data off this machine."""
    kinds = sorted(
        {
            node["class_type"]
            for node in graph.values()
            if isinstance(info.get(node["class_type"]), dict)
            and info[node["class_type"]].get("api_node") is True
        }
    )
    if not kinds:
        return None
    return (
        f"These nodes may send prompts or media to an external service ({', '.join(kinds)}). "
        "Check what they share before approving."
    )


def _canonical_ids(graph: Object) -> dict[str, int]:
    """Map each node ID to the same integer ID in the editable copy, or refuse."""
    positions: dict[str, int] = {}
    for key in graph:
        if (
            not key.isascii()
            or not key.isdecimal()
            or len(key) > 16
            or str(int(key)) != key
            or int(key) >= 2**53
        ):
            raise SourceProblem(
                f"Node ID {key!r} cannot be preserved in the editable copy. "
                "Use unique nonnegative integers below 2^53 without leading zeros."
            )
        positions[key] = int(key)
    return positions


async def editable_copy(
    ctx: Context, artifact: Path, companions: list[Companion], controls: Object
) -> list[str]:
    dest = ctx.write_paths[0]
    graph = json.loads(artifact.read_text())
    positions = _canonical_ids(graph)
    if issues := _controls_shape(controls):
        raise SourceProblem(f"{issues[0]['field']}: {issues[0]['message']}")
    problems, frozen = seed_checks(graph, controls)
    if problems:
        raise SourceProblem(problems[0].message)
    saved: Object = next(
        (json.loads(c.path.read_text()) for c in companions if c.role == "layout"), {}
    )
    old = {str(n["id"]): n for n in saved.get("nodes", [])}
    url = ctx.settings.get("comfyui_url", "http://127.0.0.1:8188")
    warnings: list[str] = []
    async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=15) as client:
        media = SharedMedia(ctx.project_root, ctx.settings)
        values = await asyncio.to_thread(media.bindings, graph, binding_map(controls), ctx.inputs)
        if "slots" in controls:
            await verify_bindings(graph, controls, ctx.inputs, ctx.stop, full=False)
        for node, filename in values.items():
            if path := frozen_loader_conflict(graph, controls, node, filename):
                warnings.append(
                    f"Frozen {path} differs from the bound filename. "
                    "The copy uses the bound photo. Restore the frozen value to publish."
                )
            graph[node]["inputs"][LOADER_WIDGETS[graph[node]["class_type"]]] = filename
        defs = (await client.get("/object_info")).raise_for_status().json()
    bad_links, cycles = check_links(graph, defs)
    if bad_links or cycles:
        raise SourceProblem((bad_links or cycles)[0].message)
    nodes: dict[str, Object] = {}
    links: list[list[Any]] = []
    routed = False
    # Keep the proposed draw start when it differs from the graph's original literal.
    for control in controls.get("randomness", []):
        if control["path"] not in frozen:
            JsonPointer(control["path"]).set(graph, control["start"], inplace=True)
    for i, (key, row) in enumerate(graph.items()):
        kind = row["class_type"]
        if kind not in defs:
            raise SourceProblem(f"Node {key}: {kind} is not installed")
        definition = defs[kind]
        inputs = row["inputs"]
        if kind == "SaveVideo" and (issue := writer_problem(row, definition)):
            raise SourceProblem(f"Node {key}: {issue}")
        if kind in SAVER_KINDS and not isinstance(inputs.get("filename_prefix"), list):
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
            if kind == "SaveVideo" and name == "format":
                widgets.extend(
                    [
                        inputs["format"],
                        inputs["format.codec"],
                        inputs.get("format.codec.encoding", "auto"),
                    ]
                )
                continue
            if kind == "SaveVideo" and name == "codec":
                continue  # Legacy hidden control.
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
