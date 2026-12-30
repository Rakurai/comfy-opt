"""Mechanical validation, exact edits and request checks for ComfyUI API JSON.

Plain module functions matching ``loam.adapter.Adapter`` (context first, no self).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx
import jsonpatch
from jsonpointer import EndOfList, JsonPointer, JsonPointerException
from loam.adapter import Basis, Context, Object, Validation
from loam.models import Diagnostic

from comfy_opt.sources import eligible_sources

DEFAULT_URL = "http://127.0.0.1:8188"
POLICIES = ("fixed", "increment", "random")
PATCH_OPS = ("add", "remove", "replace", "move", "copy", "test")
OBJECT_INFO_TIMEOUT = 20.0

# ---------------------------------------------------------------- helpers


def validate_diag(category: str, message: str, **details: Any) -> Diagnostic:
    return Diagnostic(category=category, message=message, details=details)


def validate_is_link(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], (str, int))
        and not isinstance(value[0], bool)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def validate_is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_pointer_ok(pointer: Any) -> bool:
    if not isinstance(pointer, str):
        return False
    try:
        JsonPointer(pointer)
    except JsonPointerException:
        return False
    return True


def validate_tokens(pointer: str) -> list[str]:
    return list(JsonPointer(pointer).parts)


_MISSING = object()


def validate_resolve(doc: Any, pointer: str) -> Any:
    try:
        value = JsonPointer(pointer).resolve(doc, default=_MISSING)
    except JsonPointerException:
        return _MISSING
    return _MISSING if isinstance(value, EndOfList) else value


def validate_read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_canonical(doc: Any) -> str:
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def validate_controls_shape(controls: Any, prefix: str = "controls") -> list[Object]:
    """Structural problems in a control document, as {field, message}."""
    out: list[Object] = []

    def bad(field: str, message: str) -> None:
        out.append({"field": f"{prefix}{field}", "message": message})

    if not isinstance(controls, dict):
        return [{"field": prefix, "message": "controls must be an object"}]
    for key in controls:
        if key not in ("randomness", "frozen", "images"):
            bad(f".{key}", "unknown control section")
    rand = controls.get("randomness", [])
    if not isinstance(rand, list):
        bad(".randomness", "must be a list")
    else:
        seen: set[str] = set()
        for i, item in enumerate(rand):
            at = f".randomness.{i}"
            if not isinstance(item, dict):
                bad(at, "must be an object")
                continue
            path = item.get("path")
            if not validate_pointer_ok(path) or not path:
                bad(f"{at}.path", "must be a JSON pointer such as /3/inputs/seed")
            elif path in seen:
                bad(f"{at}.path", f"duplicate randomness source {path}")
            else:
                seen.add(path)
            if item.get("policy") not in POLICIES:
                bad(f"{at}.policy", f"must be one of {', '.join(POLICIES)}")
            if not validate_is_int(item.get("start")) or not 0 <= item["start"] < 2**64:
                bad(f"{at}.start", "must be an unsigned 64-bit integer")
    frozen = controls.get("frozen", [])
    if not isinstance(frozen, list):
        bad(".frozen", "must be a list")
    else:
        for i, ptr in enumerate(frozen):
            if not validate_pointer_ok(ptr) or not ptr:
                bad(f".frozen.{i}", "must be a JSON pointer")
    images = controls.get("images", {})
    if not isinstance(images, dict):
        bad(".images", "must map loader node IDs to binding names")
    else:
        for node, name in images.items():
            if not isinstance(name, str) or not name:
                bad(f".images.{node}", "binding name must be a non-empty string")
    return out


def validate_patch_shape(edits: Any, field: str) -> list[Object]:
    if not isinstance(edits, list) or not edits:
        return [{"field": field, "message": "must be a non-empty list of RFC 6902 operations"}]
    out: list[Object] = []
    for i, edit in enumerate(edits):
        at = f"{field}.{i}"
        if not isinstance(edit, dict):
            out.append({"field": at, "message": "operation must be an object"})
            continue
        op = edit.get("op")
        if op not in PATCH_OPS:
            out.append({"field": f"{at}.op", "message": f"must be one of {', '.join(PATCH_OPS)}"})
            continue
        if not validate_pointer_ok(edit.get("path")):
            out.append({"field": f"{at}.path", "message": "must be a JSON pointer"})
        if op in ("add", "replace", "test") and "value" not in edit:
            out.append({"field": f"{at}.value", "message": f"{op} requires a value"})
        if op in ("move", "copy") and not validate_pointer_ok(edit.get("from")):
            out.append({"field": f"{at}.from", "message": f"{op} requires a from pointer"})
    return out


# ---------------------------------------------------------------- check_request


def check_request(kind: str, request: Object, settings: Object) -> list[Object]:
    """Refuse malformed requests at the affected field before acceptance."""
    out: list[Object] = []
    if kind == "change":
        source = request.get("source", {})
        if not isinstance(source, dict):
            out.append({"field": "source", "message": "must be an object"})
        elif "edits" in source:
            out += validate_patch_shape(source["edits"], "source.edits")
        elif source.get("kind") == "edits":
            out.append({"field": "source.edits", "message": "exact edits require source.edits"})
        if "controls" in request:
            out += validate_controls_shape(request["controls"])
            if not out:
                for idx, item in enumerate(request["controls"].get("randomness", [])):
                    if (
                        item["path"] in request["controls"].get("frozen", [])
                        and item["policy"] != "fixed"
                    ):
                        out.append(
                            {
                                "field": f"controls.randomness.{idx}.policy",
                                "message": "Frozen sources must stay fixed",
                            }
                        )
        if not out and isinstance(request.get("review_controls"), dict):
            out += check_review(request["review_controls"], request)
        out += validate_execution(request.get("execution"))
    elif kind in ("create", "update"):
        values = request.get("settings", request)
        out += validate_settings_shape(values if isinstance(values, dict) else {}, settings)
        if not isinstance(values, dict):
            out.append({"field": "settings", "message": "must be an object"})
    elif kind == "execute":
        out += validate_execution(request)
    elif kind == "observe":
        questions = request.get("questions", request.get("rubric", {}).get("questions", []))
        if not isinstance(questions, list):
            out.append({"field": "questions", "message": "must be a list"})
        else:
            for i, q in enumerate(questions):
                if not isinstance(q, dict) or not q.get("id"):
                    out.append({"field": f"questions.{i}", "message": "needs an id"})
    return out


def check_review(review: Object, request: Object) -> list[Object]:
    """The final request must settle every source and image binding that was reviewed."""
    out: list[Object] = []
    current = request.get("controls") or {}
    required = {row["path"] for row in review.get("randomness", []) if "path" in row}
    actual = {row["path"] for row in current.get("randomness", [])}
    if actual != required:
        out.append(
            {
                "field": "controls.randomness",
                "message": "Confirm the policy for each reviewed source: "
                + ", ".join(sorted(required ^ actual)),
            }
        )
    if set(review.get("frozen", [])) - set(current.get("frozen", [])):
        out.append({"field": "controls.frozen", "message": "Keep inherited frozen inputs"})
    images = review.get("images")
    supplied = request.get("inputs")
    supplied = supplied if isinstance(supplied, dict) else {}
    if isinstance(images, dict):
        for binding in sorted({b for b in images.values() if isinstance(b, str)}):
            if binding not in supplied:
                out.append(
                    {
                        "field": f"inputs.{binding}",
                        "message": f"Supply the image for reviewed binding {binding}",
                    }
                )
    return out


def validate_execution(spec: Any) -> list[Object]:
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [{"field": "execution", "message": "must be an object"}]
    out: list[Object] = []
    count = spec.get("count", 1)
    if not validate_is_int(count) or count < 1:
        out.append({"field": "execution.count", "message": "must be a positive integer"})
    inputs = spec.get("inputs", {})
    if not isinstance(inputs, dict):
        out.append({"field": "execution.inputs", "message": "must map binding names to paths"})
    return out


def validate_settings_shape(values: Object, existing: Object) -> list[Object]:
    out: list[Object] = []
    url = values.get("comfyui_url", existing.get("comfyui_url", DEFAULT_URL))
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        out.append({"field": "settings.comfyui_url", "message": "must be an http(s) URL"})
    for key in ("workflows_dir", "input_dir", "output_dir"):
        if key in values and (not isinstance(values[key], str) or not values[key]):
            out.append({"field": f"settings.{key}", "message": "must be a non-empty path"})
    return out


# ---------------------------------------------------------------- apply_edits


async def apply_edits(ctx: Context, candidate: Path, edits: list[Object]) -> list[Diagnostic]:
    """Apply RFC 6902 operations in order. Writes only on full success."""
    try:
        doc = validate_read_json(candidate)
    except (OSError, ValueError) as exc:
        return [validate_diag("candidate", f"Cannot read candidate: {exc}", path=str(candidate))]
    problems = validate_patch_shape(edits, "edits")
    if problems:
        first = problems[0]
        return [validate_diag("candidate", first["message"], field=first["field"])]
    for i, edit in enumerate(edits):
        try:
            doc = jsonpatch.apply_patch(doc, [edit], in_place=False)
        except (jsonpatch.JsonPatchException, JsonPointerException) as exc:
            return [
                validate_diag(
                    "candidate",
                    f"Edit {i} ({edit['op']} {edit.get('path')}) cannot be applied: {exc}",
                    edit=i,
                    op=edit["op"],
                    path=edit.get("path"),
                )
            ]
    candidate.write_text(validate_canonical(doc), encoding="utf-8")
    return []


# ---------------------------------------------------------------- validate


def validate_load_graph(path: Path) -> tuple[dict[str, Any] | None, list[Diagnostic]]:
    try:
        doc = validate_read_json(path)
    except OSError as exc:
        return None, [validate_diag("candidate", f"Cannot read candidate: {exc}")]
    except ValueError as exc:
        return None, [validate_diag("candidate", f"Candidate is not valid JSON: {exc}")]
    if isinstance(doc, dict) and "nodes" in doc and "links" in doc:
        return None, [
            validate_diag("candidate", "Candidate is a UI save; API JSON is required (convert it)")
        ]
    if not isinstance(doc, dict) or not doc:
        return None, [validate_diag("candidate", "API JSON must be an object of node IDs")]
    out: list[Diagnostic] = []
    for nid, node in doc.items():
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("class_type"), str)
            or not isinstance(node.get("inputs"), dict)
        ):
            out.append(
                validate_diag("candidate", f"Node {nid} needs class_type and inputs", node=nid)
            )
    return (None, out) if out else (doc, [])


def validate_links(
    graph: dict[str, Any], info: dict[str, Any] | None
) -> tuple[list[Diagnostic], list[Diagnostic]]:
    """Returns (link diagnostics, cycle diagnostics)."""
    diags: list[Diagnostic] = []
    edges: dict[str, set[str]] = {n: set() for n in graph}
    for nid, node in graph.items():
        for name, value in node["inputs"].items():
            if not validate_is_link(value):
                continue
            src = str(value[0])
            if src not in graph:
                diags.append(
                    validate_diag(
                        "candidate",
                        f"Node {nid} input {name} links to missing node {src}",
                        node=nid,
                        input=name,
                    )
                )
                continue
            edges[nid].add(src)
            outputs = (info or {}).get(graph[src]["class_type"], {}).get("output")
            if isinstance(outputs, list):
                if value[1] < 0 or value[1] >= len(outputs):
                    diags.append(
                        validate_diag(
                            "candidate",
                            f"Node {nid} input {name} uses output {value[1]} of node {src}, "
                            f"which has {len(outputs)}",
                            node=nid,
                            input=name,
                        )
                    )
                else:
                    diags += validate_link_type(graph, info or {}, nid, name, outputs[value[1]])
    return diags, validate_cycles(edges)


def validate_link_type(
    graph: dict[str, Any], info: dict[str, Any], nid: str, name: str, out_type: Any
) -> list[Diagnostic]:
    spec = validate_input_spec(info.get(graph[nid]["class_type"], {}), name)
    if spec is None or not isinstance(out_type, str) or not isinstance(spec[0], str):
        return []
    wanted = {t.strip() for t in spec[0].split(",")}
    have = {t.strip() for t in out_type.split(",")}
    if "*" in wanted or "*" in have or wanted & have:
        return []
    return [
        validate_diag(
            "candidate",
            f"Node {nid} input {name} expects {spec[0]} but is linked to {out_type}",
            node=nid,
            input=name,
        )
    ]


def validate_cycles(edges: dict[str, set[str]]) -> list[Diagnostic]:
    state: dict[str, int] = {}
    found: list[str] = []

    def visit(n: str) -> None:
        stack = [(n, iter(sorted(edges[n])))]
        state[n] = 1
        while stack:
            node, it = stack[-1]
            for nxt in it:
                if state.get(nxt) == 1:
                    found.append(nxt)
                elif nxt not in state:
                    state[nxt] = 1
                    stack.append((nxt, iter(sorted(edges[nxt]))))
                    break
            else:
                state[node] = 2
                stack.pop()

    for n in sorted(edges):
        if n not in state:
            visit(n)
    return [
        validate_diag("candidate", f"Graph has a cycle through node {n}", node=n)
        for n in sorted(set(found))
    ]


def validate_input_spec(node_info: dict[str, Any], name: str) -> list[Any] | None:
    groups = node_info.get("input", {})
    for group in ("required", "optional"):
        spec = groups.get(group, {}).get(name)
        if isinstance(spec, list) and spec:
            return spec
    return None


def validate_combo_options(spec: list[Any]) -> list[Any] | None:
    if isinstance(spec[0], list):
        return spec[0]
    if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        opts = spec[1].get("options")
        return opts if isinstance(opts, list) else None
    return None


def validate_resources(
    ctx: Context,
    graph: dict[str, Any],
    info: dict[str, Any],
    basis_graph: dict[str, Any] | None,
    bound_loaders: set[str],
) -> list[Diagnostic]:
    """Installed nodes, required inputs, combo choices and numeric bounds."""
    out: list[Diagnostic] = []
    free = ctx.source_kind == "instruction"
    for nid in sorted(graph):
        node = graph[nid]
        cls = node["class_type"]
        base = (basis_graph or {}).get(nid)
        inherited_cls = isinstance(base, dict) and base.get("class_type") == cls
        if cls not in info:
            out.append(
                validate_diag(
                    "candidate" if free and not inherited_cls else "dependency",
                    f"Node {nid} uses {cls}, which is not installed",
                    node=nid,
                    class_type=cls,
                )
            )
            continue
        for name in sorted(info[cls].get("input", {}).get("required", {})):
            if name not in node["inputs"]:
                out.append(
                    validate_diag(
                        "candidate",
                        f"Node {nid} ({cls}) lacks required input {name}",
                        node=nid,
                        input=name,
                    )
                )
        for name, value in sorted(node["inputs"].items()):
            spec_ = validate_input_spec(info[cls], name)
            if spec_ is None or validate_is_link(value):
                continue
            options = validate_combo_options(spec_)
            if options is not None:
                if value in options or (nid in bound_loaders and name == "image"):
                    continue
                inherited = isinstance(base, dict) and base.get("inputs", {}).get(name) == value
                out.append(
                    validate_diag(
                        "candidate" if free and not inherited else "dependency",
                        f"Node {nid} input {name}={value!r} is not among installed choices",
                        node=nid,
                        input=name,
                        value=value,
                    )
                )
                continue
            out += validate_bounds(nid, name, value, spec_)
    return out


def validate_bounds(nid: str, name: str, value: Any, spec: list[Any]) -> list[Diagnostic]:
    kind = spec[0]
    opts = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
    where = {"node": nid, "input": name}
    if kind in ("INT", "FLOAT"):
        ok = (
            validate_is_int(value)
            if kind == "INT"
            else isinstance(value, (int, float)) and not isinstance(value, bool)
        )
        if not ok:
            return [validate_diag("candidate", f"Node {nid} input {name} must be {kind}", **where)]
        if "min" in opts and value < opts["min"] or "max" in opts and value > opts["max"]:
            return [
                validate_diag(
                    "candidate",
                    f"Node {nid} input {name}={value} is outside "
                    f"[{opts.get('min')}, {opts.get('max')}]",
                    **where,
                )
            ]
    elif kind == "BOOLEAN" and not isinstance(value, bool):
        return [validate_diag("candidate", f"Node {nid} input {name} must be boolean", **where)]
    elif kind == "STRING" and not isinstance(value, str):
        return [validate_diag("candidate", f"Node {nid} input {name} must be a string", **where)]
    return []


def validate_source_keys(graph: dict[str, Any], pointer: str) -> set[tuple[Any, ...]]:
    """Identities of the value source behind a pointer, for shared-source detection."""
    value = validate_resolve(graph, pointer)
    if validate_is_link(value):
        return {("out", str(value[0]), value[1])}
    keys: set[tuple[Any, ...]] = {("lit", pointer)}
    tokens = validate_tokens(pointer)
    if tokens:
        nid = tokens[0]
        for node in graph.values():
            for v in node["inputs"].values():
                if validate_is_link(v) and str(v[0]) == nid:
                    keys.add(("out", nid, v[1]))
    return keys


def validate_is_graph(doc: Any) -> bool:
    return (
        isinstance(doc, dict)
        and bool(doc)
        and all(
            isinstance(n, dict)
            and isinstance(n.get("class_type"), str)
            and isinstance(n.get("inputs"), dict)
            for n in doc.values()
        )
    )


def validate_pointer_list(section: Any) -> list[str]:
    return [p for p in section if isinstance(p, str)] if isinstance(section, list) else []


def validate_requested_choices(controls: Object, requested: Object) -> list[Diagnostic]:
    """Delegated work keeps every explicit randomness choice the operator requested."""
    final = {
        item["path"]: item
        for item in controls.get("randomness", [])
        if isinstance(item, dict) and "path" in item
    }
    out: list[Diagnostic] = []
    for want in requested.get("randomness", []) if isinstance(requested, dict) else []:
        if not isinstance(want, dict) or not isinstance(want.get("path"), str):
            continue
        ptr = want["path"]
        got = final.get(ptr)
        if got is None:
            out.append(validate_diag("candidate", f"Requested source {ptr} is missing", path=ptr))
        elif any(got.get(k) != want[k] for k in ("policy", "start") if k in want):
            out.append(
                validate_diag(
                    "candidate",
                    f"Requested policy and start for {ptr} must be kept: "
                    f"{want.get('policy')} from {want.get('start')}",
                    path=ptr,
                )
            )
    return out


def validate_locks(
    graph: dict[str, Any],
    basis_graph: dict[str, Any] | None,
    controls: Object,
    basis_controls: Object,
    requested: Object,
) -> list[Diagnostic]:
    """Inherited and requested frozen values survive even when the final controls omit them."""
    final = set(validate_pointer_list(controls.get("frozen")))
    starts = {
        item["path"]: item["start"]
        for item in requested.get("randomness", [])
        if isinstance(item, dict) and "path" in item and "start" in item
    }
    out: list[Diagnostic] = []
    requested_frozen = validate_pointer_list(requested.get("frozen"))
    origins = {p: "final" for p in final}
    origins |= {p: "requested" for p in requested_frozen}
    origins |= {p: "inherited" for p in validate_pointer_list(basis_controls.get("frozen"))}
    for ptr, origin in origins.items():
        if ptr not in final:
            out.append(
                validate_diag("candidate", f"Keep {origin} frozen input {ptr}", path=ptr)
            )
        value = validate_resolve(graph, ptr)
        if value is _MISSING:
            if ptr not in final:
                out.append(validate_diag("candidate", f"Frozen input {ptr} was removed", path=ptr))
            continue
        expected = starts.get(ptr, _MISSING) if ptr in requested_frozen else _MISSING
        if expected is _MISSING and basis_graph is not None:
            expected = validate_resolve(basis_graph, ptr)
        if expected is not _MISSING and expected != value:
            out.append(
                validate_diag(
                    "candidate",
                    f"Frozen input {ptr} changed from {expected!r} to {value!r}",
                    path=ptr,
                )
            )
    return out


def validate_missing_sources(
    graph: dict[str, Any], basis_graph: dict[str, Any] | None, controls: Object
) -> list[Diagnostic]:
    """Every eligible stochastic source needs a policy or a freeze in the final controls."""
    covered = {
        item["path"]
        for item in controls.get("randomness", [])
        if isinstance(item, dict) and "path" in item
    } | set(validate_pointer_list(controls.get("frozen")))
    inherited = eligible_sources(basis_graph) if basis_graph is not None else {}
    out: list[Diagnostic] = []
    for ptr in sorted(set(eligible_sources(graph)) - covered):
        if basis_graph is not None and ptr not in inherited:
            message = f"Source {ptr} was added by the edit. Update controls with its policy"
        else:
            message = f"Source {ptr} has no policy in controls"
        out.append(validate_diag("candidate", message, path=ptr))
    return out


def validate_controls(
    graph: dict[str, Any],
    basis_graph: dict[str, Any] | None,
    controls: Object,
    ctx: Context,
    basis_controls: Object | None = None,
) -> tuple[list[Diagnostic], list[str], list[str]]:
    """Returns (diagnostics, checked, deferred) for the control document."""
    diags: list[Diagnostic] = []
    deferred: list[str] = []
    shape = validate_controls_shape(controls)
    for problem in shape:
        diags.append(validate_diag("candidate", f"{problem['field']}: {problem['message']}"))
    if shape:
        return diags, ["controls"], deferred
    checked = ["controls", "frozen values", "shared sources"]
    eligible = eligible_sources(graph)
    requested = ctx.requested_controls
    diags += validate_locks(graph, basis_graph, controls, basis_controls or {}, requested)
    diags += validate_missing_sources(graph, basis_graph, controls)
    if ctx.source_kind == "instruction":
        diags += validate_requested_choices(controls, requested)
    members: list[tuple[str, str, str, int]] = []  # pointer, role, policy, start
    for item in controls.get("randomness", []):
        ptr = item["path"]
        value = validate_resolve(graph, ptr)
        if value is _MISSING:
            diags.append(
                validate_diag("candidate", f"Randomness source {ptr} does not exist", path=ptr)
            )
            continue
        if validate_is_link(value):
            if item["policy"] != "fixed":
                diags.append(
                    validate_diag("candidate", f"{ptr} is linked. Vary its source instead.")
                )
        elif ptr not in eligible:
            diags.append(
                validate_diag(
                    "candidate",
                    f"{ptr} is not a seed input, so it cannot be a randomness source",
                    path=ptr,
                )
            )
            continue
        before = _MISSING if basis_graph is None else validate_resolve(basis_graph, ptr)
        if before is not _MISSING and before != value and item["start"] != value:
            diags.append(
                validate_diag(
                    "candidate", f"Edited seed {ptr} disagrees with the requested start value."
                )
            )
        if ptr in controls.get("frozen", []) and item["start"] != value:
            diags.append(validate_diag("candidate", f"Frozen value at {ptr} must remain unchanged"))
        members.append((ptr, "randomness", item["policy"], item.get("start", 0)))
    for ptr in controls.get("frozen", []):
        value = validate_resolve(graph, ptr)
        if value is _MISSING:
            diags.append(validate_diag("candidate", f"Frozen input {ptr} does not exist", path=ptr))
            continue
        members.append((ptr, "frozen", "fixed", 0))
    keyed = [(m, validate_source_keys(graph, m[0])) for m in members]
    reported: set[tuple[str, str]] = set()
    for i, (a, ka) in enumerate(keyed):
        for b, kb in keyed[i + 1 :]:
            if not ka & kb or a[0] == b[0] and a[1] == b[1]:
                continue
            varies = {a[2] != "fixed", b[2] != "fixed"}
            differs = (a[2], a[3]) != (b[2], b[3])
            if "frozen" in (a[1], b[1]) and True in varies or differs and True in varies:
                pair = (min(a[0], b[0]), max(a[0], b[0]))
                if pair in reported:
                    continue
                reported.add(pair)
                diags.append(
                    validate_diag(
                        "candidate",
                        f"{a[0]} and {b[0]} share one source and cannot vary independently",
                        paths=[a[0], b[0]],
                    )
                )
    images = controls.get("images", {})
    if images:
        checked.append("image bindings")
        for loader, binding in sorted(images.items()):
            node = graph.get(str(loader))
            if node is None or "image" not in node["inputs"]:
                diags.append(
                    validate_diag(
                        "candidate",
                        f"Image loader {loader} is not a node with an image input",
                        node=loader,
                    )
                )
                continue
            bound = ctx.inputs.get(binding)
            if bound is None:
                deferred.append(f"image binding {binding}: no input supplied for node {loader}")
                continue
            for p in bound if isinstance(bound, list) else [bound]:
                if not Path(p).is_file():
                    diags.append(
                        validate_diag(
                            "dependency",
                            f"Input image for binding {binding} is missing: {p}",
                            node=loader,
                            path=str(p),
                        )
                    )
    return diags, checked, deferred


async def validate_object_info(url: str) -> tuple[dict[str, Any] | None, str]:
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=OBJECT_INFO_TIMEOUT) as client:
            resp = await client.get(f"{url.rstrip('/')}/object_info")
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(data, dict):
        return None, "object_info is not an object"
    return data, ""


def validate_unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))


async def validate(
    ctx: Context, candidate: Path, basis: Basis | None, controls: Object
) -> Validation:
    """Run every available check; defer the ones needing a live resource."""
    result = Validation()
    graph, diags = validate_load_graph(candidate)
    result.checked.append("readable API JSON")
    result.diagnostics += diags
    if graph is None:
        result.deferred.append("graph, controls and installed resources: no readable graph")
        return result
    basis_graph: dict[str, Any] | None = None
    if basis is not None:
        try:
            loaded = validate_read_json(basis.artifact)
        except (OSError, ValueError):
            loaded = None
        if validate_is_graph(loaded):
            basis_graph = loaded
        else:
            result.deferred.append("inherited values: basis artifact unreadable")

    info: dict[str, Any] | None = None
    url = str(ctx.settings.get("comfyui_url") or DEFAULT_URL)
    if ctx.stop.is_set():
        result.deferred.append("installed nodes and resources: stopped before contacting ComfyUI")
    else:
        info, reason = await validate_object_info(url)
        if info is None:
            result.deferred.append(f"installed nodes and resources: ComfyUI unreachable ({reason})")
            result.diagnostics.append(
                validate_diag(
                    "infrastructure", f"ComfyUI at {url} did not provide object_info: {reason}"
                )
            )

    link_diags, cycle_diags = validate_links(graph, info)
    result.checked += ["graph structure", "links", "cycles"]
    result.diagnostics += link_diags + cycle_diags

    control_diags, checked, deferred = validate_controls(
        graph, basis_graph, controls, ctx, basis.controls if basis else None
    )
    result.diagnostics += control_diags
    result.checked += checked
    result.deferred += deferred

    if info is not None:
        bound = (
            {str(n) for n, b in controls.get("images", {}).items() if b in ctx.inputs}
            if isinstance(controls.get("images"), dict)
            else set()
        )
        result.checked += ["installed nodes", "installed resources", "input bounds"]
        result.diagnostics += validate_resources(ctx, graph, info, basis_graph, bound)

    result.checked = validate_unique(result.checked)
    return result
