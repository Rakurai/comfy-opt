"""Read-only workflow inspection, literal fields for exact edits and sample locks."""

import asyncio
import copy
import math
from typing import Any

from jsonpointer import JsonPointer
from loam.adapter import Object

from comfy_opt.render import RENDER_RESOURCE_INPUTS
from comfy_opt.shared import (
    LOADER_WIDGETS,
    SAVER_KINDS,
    binding_map,
    check_declarations,
    loads_media,
)
from comfy_opt.sources import _SEEDS, MAX_SEED, covered, eligible_sources, frozen_sources
from comfy_opt.validate import (
    _MISSING,
    MODEL_EXTENSIONS,
    _combo_options,
    _controls_shape,
    _input_spec,
    _is_graph,
    _is_int,
    _is_link,
    _pointer_list,
    _resolve,
    object_info,
)

_SCALARS = {"INT": "integer", "FLOAT": "number", "STRING": "text", "BOOLEAN": "boolean"}
_UNAVAILABLE = (
    "Installed node definitions are unavailable. Start this project's ComfyUI to list "
    "editable fields, or edit the workflow with JSON Patch."
)


async def inspect_workflow(
    settings: Object, graph: Object, controls: Object, inputs: dict[str, str | list[str]]
) -> str:
    """Describe effective inputs and literal resource choices without validating a request."""
    if not _is_graph(graph):
        return "Unknown workflow structure. Bindings and resources unavailable."
    images = binding_map(controls)
    if not isinstance(images, dict) or not all(isinstance(v, str) for v in images.values()):
        return "Invalid media bindings. Workflow inspection incomplete."

    info: Object | None = None
    url = settings.get("comfyui_url")
    if isinstance(url, str) and url:
        # Keep time to report bindings inside the caller's inspection deadline.
        try:
            async with asyncio.timeout(3):
                info, _ = await object_info(url)
        except TimeoutError:
            pass

    loaders: dict[str, list[str]] = {nid: [] for nid in graph if loads_media(graph, nid)}
    resources: list[str] = []
    conditioning: list[str] = []
    for nid, node in graph.items():
        cls = node["class_type"]
        if cls == "ConditioningZeroOut":
            conditioning.append(f"{nid} {cls} zeros incoming text embeddings.")
        if cls in {"KSampler", "KSamplerAdvanced"} and node["inputs"].get("cfg") == 1:
            conditioning.append(f"{nid} {cls} at CFG 1 normally ignores negative conditioning.")
        definition = info.get(cls) if info else None
        if info and cls not in info:
            resources.append(f"{nid} {cls} (node not listed)")
        for name, value in node["inputs"].items():
            if _is_link(value) and str(value[0]) in loaders:
                loaders[str(value[0])].append(f"out{value[1]} → {nid} {cls}.{name}")
            if not isinstance(value, str) or (nid in images and name == LOADER_WIDGETS.get(cls)):
                continue
            if name not in RENDER_RESOURCE_INPUTS and not (
                "load" in cls.lower() and value.lower().endswith(MODEL_EXTENSIONS)
            ):
                continue
            spec = _input_spec(definition, name) if isinstance(definition, dict) else None
            options = _combo_options(spec) if spec else None
            status = "unknown"
            if options is not None:
                status = "listed" if value in options else "not listed"
            resources.append(f"{nid} {cls}.{name} = {value!r} ({status})")

    lines = _image_bindings(images, loaders, inputs)
    lines.extend(conditioning)
    if not info:
        lines.append("Project catalog unavailable. Resource availability unknown.")
    lines.append("Recognized resources (listing does not guarantee loading)")
    lines.extend(resources or ["None identified"])
    summary = "\n".join(lines)
    if len(summary) > 2000:
        return summary[:1950].rsplit("\n", 1)[0] + "\n… partial inspection"
    return summary


def _image_bindings(
    images: Object, loaders: dict[str, list[str]], inputs: dict[str, str | list[str]]
) -> list[str]:
    lines = ["Effective file bindings (file labels only)"] if loaders or inputs or images else []
    used: set[str] = set()
    for nid, consumers in loaders.items():
        binding = images.get(nid)
        source = "unbound"
        if binding:
            used.add(binding)
            files = repr(inputs[binding]) if inputs.get(binding) else "not supplied"
            source = f"{binding!r} = {files}"
        lines.append(f"Loader {nid}: {source}, {', '.join(consumers) or 'no consumers'}")
    for nid in sorted(images.keys() - loaders.keys()):
        lines.append(f"{nid}: binding {images[nid]!r} has no media loader")
    for key in sorted(inputs.keys() - used):
        lines.append(f"{key!r} supplied but not bound")
    return lines


def _bound(opts: Object, key: str) -> int | float | None:
    value = opts.get(key)
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _field(spec: list[Any], value: Any) -> tuple[str, Object] | None:
    """The field type and its bounds or choices, or None when the literal is unsupported."""
    opts = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
    if opts.get("forceInput") or opts.get("control_after_generate"):
        return None
    detail: Object = {"min": None, "max": None, "choices": []}
    options = _combo_options(spec)
    if options is not None:
        if not all(isinstance(o, str) for o in options) or value not in options:
            return None
        return "text", detail | {"choices": list(options)}
    kind = _SCALARS.get(spec[0]) if isinstance(spec[0], str) else None
    if kind == "integer" and _is_int(value):
        return kind, detail | {"min": _bound(opts, "min"), "max": _bound(opts, "max")}
    if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return kind, detail | {"min": _bound(opts, "min"), "max": _bound(opts, "max")}
    if kind == "text" and isinstance(value, str) or kind == "boolean" and isinstance(value, bool):
        return kind, detail
    return None


async def scalar_fields(
    settings: Object, graph: Object, controls: Object
) -> tuple[list[Object], str | None]:
    """Literal fields that exact edits can change, from this project's node definitions."""
    problems = _controls_shape(controls)
    if not _is_graph(graph) or problems:
        return [], "The workflow or its controls are not valid. Fix them before listing fields."
    url = settings.get("comfyui_url")
    if not isinstance(url, str) or not url:
        return [], _UNAVAILABLE
    info, _ = await object_info(url)
    if not info:
        return [], _UNAVAILABLE
    frozen = _pointer_list(controls.get("frozen"))
    hidden = set(eligible_sources(graph))
    hidden.update(row["path"] for row in controls.get("randomness", []))
    # A constant feeding a seed is randomness even when other inputs share it.
    feeders = {
        str(link[0])
        for node in graph.values()
        if _is_link(link := node["inputs"].get(_SEEDS.get(node["class_type"], "")))
    }
    fields: list[Object] = []
    for node_id, node in graph.items():
        if node_id in feeders:
            continue
        definition = info.get(node["class_type"])
        if not isinstance(definition, dict):
            continue
        for name, value in node["inputs"].items():
            path = JsonPointer.from_parts([node_id, "inputs", name]).path
            spec = _input_spec(definition, name)
            if (
                spec is None
                or _is_link(value)
                or path in hidden
                or covered(path, frozen)
                or (name == LOADER_WIDGETS.get(node["class_type"]))
                or (node["class_type"] in SAVER_KINDS and name == "filename_prefix")
            ):
                continue
            found = _field(spec, value)
            if found:
                kind, detail = found
                fields.append(
                    dict(
                        node=node_id,
                        class_type=node["class_type"],
                        field=name,
                        path=path,
                        value=value,
                        type=kind,
                        **detail,
                    )
                )
    return fields, None


def _fail(message: str) -> ValueError:
    return ValueError(f"Cannot lock this sample: {message}")


def _check_row(row: Object, recorded: Object | None, draw: Any, actual: int) -> str | None:
    """Why the recorded override cannot have produced the submitted value, if it cannot."""
    path, policy, start = row["path"], row["policy"], row["start"]
    if recorded is None:
        return f"the sample records no override for {path}"
    if recorded.get("policy") != policy:
        return f"{path} was submitted as {recorded.get('policy')!r} but the controls say {policy!r}"
    value = recorded.get("value")
    if type(value) is not int:
        return f"the recorded value for {path} is not an integer"
    if value != actual:
        return f"{path} was recorded as {value} but the submitted graph has {actual}"
    if policy == "fixed" and value != start:
        return f"{path} is fixed at {start} but was submitted as {value}"
    if policy == "increment":
        if not _is_int(draw) or draw < 1:
            return f"the sample has no draw number to check increment source {path}"
        if value != start + draw - 1:
            return f"{path} should be {start + draw - 1} for draw {draw} but was {value}"
    return None


def lock_controls(graph: Object, controls: Object, submitted: Object) -> Object:
    """Fresh controls fixing every stochastic source to the value actually submitted."""
    if not _is_graph(graph):
        raise _fail("the submitted graph is not an API graph")
    if problems := _controls_shape(controls):
        raise _fail("; ".join(f"{p['field']}: {p['message']}" for p in problems))
    blockers: list[str] = []
    sources = eligible_sources(graph, blockers)
    if blockers:
        raise _fail(". ".join(blockers))
    overrides = submitted.get("overrides") if isinstance(submitted, dict) else None
    if not isinstance(overrides, list) or not all(
        isinstance(o, dict) and isinstance(o.get("path"), str) for o in overrides
    ):
        raise _fail("missing or invalid override paths")
    recorded = {o["path"]: o for o in overrides}
    if len(recorded) != len(overrides):
        raise _fail("the sample records one path more than once")
    frozen_paths = set(_pointer_list(controls.get("frozen")))
    for path in sorted(frozen_paths):
        if _resolve(graph, path) is _MISSING:
            raise _fail(f"frozen input {path} is not in the submitted graph")

    frozen = frozen_sources(graph, frozen_paths)
    rows: list[Object] = []
    for row in controls.get("randomness", []):
        path = row["path"]
        if path not in sources:
            raise _fail(f"{path} is not a literal seed in the submitted graph")
        if path in frozen and (row["policy"] != "fixed" or row["start"] != sources[path]):
            raise _fail(f"frozen source {path} must stay fixed and unchanged")
        # Older draws omitted overrides only for explicitly frozen paths.
        if path not in frozen or path in recorded:
            problem = _check_row(row, recorded.get(path), submitted.get("draw"), sources[path])
            if problem:
                raise _fail(problem)
        rows.append({"path": path, "policy": "fixed", "start": sources[path]})
    known = {row["path"] for row in rows}
    if extra := sorted(str(p) for p in recorded if p not in known or p in frozen_paths):
        raise _fail(f"the sample records overrides the controls do not allow: {', '.join(extra)}")
    for path, value in sources.items():
        if path in known:
            continue
        if path not in frozen:
            raise _fail(f"source {path} has no policy in the controls")
        rows.append({"path": path, "policy": "fixed", "start": value})
    for row in rows:
        if not 0 <= row["start"] <= MAX_SEED:
            raise _fail(f"{row['path']} is outside the unsigned 64-bit range")

    check_declarations(graph, controls)
    uploads = submitted.get("uploads", {})
    images = binding_map(controls)
    if not isinstance(uploads, dict) or uploads.keys() != images.keys():
        raise _fail("recorded loader names do not match the media bindings")
    for node, name in uploads.items():
        if (
            not isinstance(name, str)
            or not name
            or not loads_media(graph, node)
            or graph[node]["inputs"][LOADER_WIDGETS[graph[node]["class_type"]]] != name
        ):
            raise _fail(f"loader {node} does not match the file submitted for the sample")
    return {**copy.deepcopy(controls), "randomness": rows}
