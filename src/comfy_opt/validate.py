"""Mechanical validation, exact edits and request checks for ComfyUI API JSON.

Plain module functions matching ``loam.adapter.Adapter`` (context first, no self).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx
import jsonpatch
from jsonpointer import EndOfList, JsonPointer, JsonPointerException
from loam.adapter import Basis, Bindings, Context, Object, Validation
from loam.models import Diagnostic

from comfy_opt.shared import (
    LOADER_WIDGETS,
    SAVER_KINDS,
    VIDEO_FORMAT,
    BindingProblem,
    SharedMedia,
    binding_map,
    check_declarations,
    frozen_loader_conflict,
    loader_file,
    loads_media,
    media_controls,
    requires_slots,
    unsupported_writer,
    verify_bindings,
)
from comfy_opt.sources import MAX_SEED, covered, eligible_sources, frozen_sources

DEFAULT_URL = "http://127.0.0.1:8188"
POLICIES = ("fixed", "increment", "random")
_UNKNOWN_SECTION = "Use randomness, frozen and images, or slots with savers for movies."
PATCH_OPS = ("add", "remove", "replace", "move", "copy", "test")
OBJECT_INFO_TIMEOUT = 20.0
MODEL_EXTENSIONS = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf")

# ---------------------------------------------------------------- helpers


def _diag(category: str, message: str, **details: Any) -> Diagnostic:
    return Diagnostic(category=category, message=message, details=details)


def _is_link(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], (str, int))
        and not isinstance(value[0], bool)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _pointer_ok(pointer: Any) -> bool:
    if not isinstance(pointer, str):
        return False
    try:
        JsonPointer(pointer)
    except JsonPointerException:
        return False
    return True


_MISSING = object()


def _resolve(doc: Any, pointer: str) -> Any:
    try:
        value = JsonPointer(pointer).resolve(doc, default=_MISSING)
    except JsonPointerException:
        return _MISSING
    return _MISSING if isinstance(value, EndOfList) else value


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical(doc: Any) -> str:
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _controls_shape(controls: Any, prefix: str = "controls") -> list[Object]:
    """Structural problems in a control document, as {field, message}."""
    out: list[Object] = []

    def bad(field: str, message: str) -> None:
        out.append({"field": f"{prefix}{field}", "message": message})

    if not isinstance(controls, dict):
        return [{"field": prefix, "message": "controls must be an object"}]
    for key in controls:
        if key not in ("randomness", "frozen", "images", "slots", "savers"):
            bad(f".{key}", _UNKNOWN_SECTION)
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
            if not _pointer_ok(path) or not path:
                bad(f"{at}.path", "must be a JSON pointer such as /3/inputs/seed")
            elif path in seen:
                bad(f"{at}.path", f"duplicate randomness source {path}")
            else:
                seen.add(path)
            if item.get("policy") not in POLICIES:
                bad(f"{at}.policy", f"must be one of {', '.join(POLICIES)}")
            if not _is_int(item.get("start")) or not 0 <= item["start"] <= MAX_SEED:
                bad(f"{at}.start", "must be an unsigned 64-bit integer")
    frozen = controls.get("frozen", [])
    if not isinstance(frozen, list):
        bad(".frozen", "must be a list")
    else:
        for i, ptr in enumerate(frozen):
            if not _pointer_ok(ptr) or not ptr:
                bad(f".frozen.{i}", "must be a JSON pointer")
    if "slots" in controls or "savers" in controls:
        try:
            binding_map(controls)
        except ValueError as exc:
            bad(".slots", str(exc))
    images = controls.get("images", {})
    if not isinstance(images, dict):
        bad(".images", "must map loader node IDs to binding names")
    else:
        for node, name in images.items():
            if not isinstance(name, str) or not name:
                bad(f".images.{node}", "binding name must be a non-empty string")
    return out


def _patch_shape(edits: Any, field: str) -> list[Object]:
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
        if not _pointer_ok(edit.get("path")):
            out.append({"field": f"{at}.path", "message": "must be a JSON pointer"})
        if op in ("add", "replace", "test") and "value" not in edit:
            out.append({"field": f"{at}.value", "message": f"{op} requires a value"})
        if op in ("move", "copy") and not _pointer_ok(edit.get("from")):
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
            out += _patch_shape(source["edits"], "source.edits")
        elif source.get("kind") == "edits":
            out.append({"field": "source.edits", "message": "exact edits require source.edits"})
        if "controls" in request:
            out += _controls_shape(request["controls"])
            if not out:
                for idx, item in enumerate(request["controls"].get("randomness", [])):
                    if (
                        covered(item["path"], request["controls"].get("frozen", []))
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
        out += _execution(request.get("execution"))
    elif kind in ("create", "update"):
        values = request.get("settings", request)
        out += _settings_shape(values if isinstance(values, dict) else {}, settings)
        if not isinstance(values, dict):
            out.append({"field": "settings", "message": "must be an object"})
    elif kind == "execute":
        out += _execution(request)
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
    """The final request must settle every source and media binding that was reviewed."""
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
    for section in ("slots", "savers"):
        if review.get(section) != current.get(section):
            out.append(
                {"field": f"controls.{section}", "message": "Keep reviewed media declarations."}
            )
    images = binding_map(review) if "slots" in review else review.get("images")
    supplied = request.get("inputs")
    supplied = supplied if isinstance(supplied, dict) else {}
    if isinstance(images, dict):
        if "slots" not in review and binding_map(current) != images:
            out.append(
                {"field": "controls.images", "message": "Keep the reviewed image associations"}
            )
        for binding in sorted({b for b in images.values() if isinstance(b, str)}):
            if binding not in supplied:
                out.append(
                    {
                        "field": f"inputs.{binding}",
                        "message": f"Supply a file for reviewed binding {binding}",
                    }
                )
    return out


def _execution(spec: Any) -> list[Object]:
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [{"field": "execution", "message": "must be an object"}]
    out: list[Object] = []
    count = spec.get("count", 1)
    if not _is_int(count) or count < 1:
        out.append({"field": "execution.count", "message": "must be a positive integer"})
    inputs = spec.get("inputs", {})
    if not isinstance(inputs, dict):
        out.append({"field": "execution.inputs", "message": "must map binding names to paths"})
    return out


def _settings_shape(values: Object, existing: Object) -> list[Object]:
    out: list[Object] = []
    url = values.get("comfyui_url", existing.get("comfyui_url", DEFAULT_URL))
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        out.append({"field": "settings.comfyui_url", "message": "must be an http(s) URL"})
    for key in ("workflows_dir", "input_dir", "output_dir"):
        if key in values and (not isinstance(values[key], str) or not values[key]):
            out.append({"field": f"settings.{key}", "message": "must be a non-empty path"})
    return out


# ---------------------------------------------------------------- apply_edits


def _class_at(doc: Any, pointer: Any) -> tuple[str, str] | None:
    """The node ID and class named by the first segment of an edit path, if any."""
    if not isinstance(pointer, str) or not isinstance(doc, dict):
        return None
    node = pointer.lstrip("/").split("/", 1)[0].replace("~1", "/").replace("~0", "~")
    entry = doc.get(node)
    kind = entry.get("class_type") if isinstance(entry, dict) else None
    return (node, kind) if isinstance(kind, str) else None


def _patched(doc: Any, edits: list[Object]) -> tuple[Any, list[Diagnostic]]:
    changed: dict[str, tuple[int, str | None]] = {}
    for i, edit in enumerate(edits):
        prior = _class_at(doc, edit.get("path"))
        try:
            doc = jsonpatch.apply_patch(doc, [edit], in_place=False)
        except (jsonpatch.JsonPatchException, JsonPointerException) as exc:
            message = f"Edit {i} ({edit['op']} {edit.get('path')}) cannot be applied: {exc}"
            details: Object = {}
            if prior:
                node, kind = prior
                details = {"node": node, "class_type": kind}
                message += f". Node {node} is {kind} at this edit"
                if node in changed:
                    j, was = changed[node]
                    message += f" (edit {j} " + (f"changed it from {was})" if was else "added it)")
            return doc, [
                _diag(
                    "candidate",
                    message,
                    edit=i,
                    op=edit["op"],
                    path=edit.get("path"),
                    **details,
                )
            ]
        after = _class_at(doc, edit.get("path"))
        if after and after != prior:
            changed[after[0]] = (i, prior[1] if prior else None)
    return doc, []


def _fit(doc: Any, controls: Object) -> list[Diagnostic]:
    """Exact edits keep the supplied controls as given, so they must still fit the result."""
    out = [_diag("candidate", f"{p['field']}: {p['message']}") for p in _controls_shape(controls)]
    if out:
        return out
    pointers = [row["path"] for row in controls.get("randomness", [])] + controls.get("frozen", [])
    for ptr in pointers:
        if _resolve(doc, ptr) is _MISSING:
            message = f"Control {ptr} does not exist after the edits"
            out.append(_diag("candidate", message, path=ptr))
    for loader in binding_map(controls):
        if not isinstance(doc, dict) or str(loader) not in doc:
            out.append(_diag("candidate", f"Media loader {loader} does not exist", node=loader))
    return out


def _changes_shape(changes: Any) -> list[Object]:
    """Structural problems in delegated control changes. Policy and start are optional."""
    if not isinstance(changes, dict):
        return [{"field": "changes", "message": "must be an object"}]
    out: list[Object] = []

    def bad(field: str, message: str) -> None:
        out.append({"field": f"changes{field}", "message": message})

    for key in changes:
        if key not in ("randomness", "frozen", "images"):
            bad(f".{key}", _UNKNOWN_SECTION)
    rows = changes.get("randomness", [])
    if not isinstance(rows, list):
        bad(".randomness", "must be a list")
        rows = []
    for i, row in enumerate(rows):
        at = f".randomness.{i}"
        if not isinstance(row, dict) or not _pointer_ok(row.get("path")) or not row["path"]:
            bad(f"{at}.path", "name the source by its workflow path such as /3/inputs/seed")
            continue
        if "policy" in row and row["policy"] not in POLICIES:
            bad(f"{at}.policy", f"must be one of {', '.join(POLICIES)}")
        if "start" in row and (not _is_int(row["start"]) or not 0 <= row["start"] <= MAX_SEED):
            bad(f"{at}.start", "must be an unsigned 64-bit integer")
    frozen = changes.get("frozen", [])
    if not isinstance(frozen, list) or not all(_pointer_ok(p) and p for p in frozen):
        bad(".frozen", "must be a list of JSON pointers")
    images = changes.get("images", {})
    if not isinstance(images, dict) or not all(isinstance(n, str) and n for n in images.values()):
        bad(".images", "must map loader node IDs to binding names")
    return out


def _requested_rows(requested: Object) -> dict[str, Object]:
    rows = requested.get("randomness", [])
    if not isinstance(rows, list):
        return {}
    return {
        row["path"]: row
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("path"), str)
    }


def _explicit_rows(requested: Object, basis_controls: Object | None) -> dict[str, Object]:
    """Requested randomness rows that differ from the parent's effective row at the same path.

    Studio copies every parent control into the requested controls, so an identical row is
    inherited and may be edited, removed or corrected. Without a basis every row is explicit.
    """
    inherited = _requested_rows(basis_controls or {})
    return {p: r for p, r in _requested_rows(requested).items() if inherited.get(p) != r}


def must_keep(requested: Object, basis: Basis | None) -> Object:
    """Show the builder the same seed choices and freezes enforced during validation."""
    parent = basis.controls if basis else {}
    rows = list(_explicit_rows(requested, parent).values())
    frozen = [*_pointer_list(parent.get("frozen")), *_pointer_list(requested.get("frozen"))]
    locks: Object = {}
    if rows:
        locks["randomness"] = rows
    if frozen:
        locks["frozen"] = list(dict.fromkeys(frozen))
    return locks


def _loader_problem(graph: dict[str, Any], node: str) -> str | None:
    """Why a node cannot carry a media binding: absent, wrong class or no media widget."""
    found = graph.get(node)
    if found is None:
        return f"Media loader {node} does not exist in the edited workflow"
    kind = found["class_type"]
    widget = LOADER_WIDGETS.get(kind)
    if widget is None:
        return f"Node {node} is {kind}, not a LoadImage or LoadVideo node"
    if not loads_media(graph, node):
        return f"Media loader {node} ({kind}) lacks its {widget} widget"
    return None


def _binding_objection(ctx: Context, graph: Object, node: str, name: str) -> Diagnostic:
    message = f"Loader {node}: no input is supplied for binding {name}."
    if not ctx.inputs:
        message += " No files were supplied. Assign an original to this binding."
    else:
        files: dict[str, str] = {}
        for binding, value in ctx.inputs.items():
            if path := loader_file(value):
                files[binding] = (
                    str(path.relative_to(ctx.project_root))
                    if path.is_relative_to(ctx.project_root)
                    else path.name
                )
        pairs = ", ".join(f"{key!r} → {file!r}" for key, file in files.items())
        message += f" Supplied bindings and files: {pairs}."
        matches = [key for key, file in files.items() if name in (file, Path(file).name)]
        if len(matches) == 1 and not (
            isinstance(ctx.inputs[matches[0]], list) and requires_slots(graph)
        ):
            correction = {"images": {node: matches[0]}}
            message += f" To use that file, include this in controls: {json.dumps(correction)}"
    return _diag("candidate", message, node=node)


def _reconcile(
    ctx: Context,
    before: Any,
    after: Any,
    controls: Object,
    changes: Object,
    basis_controls: Object | None = None,
) -> tuple[Object, list[Diagnostic]]:
    """Controls for the edited graph. Returns the original controls with any objections."""
    problems = [*_controls_shape(controls), *_changes_shape(changes)]
    if problems:
        return controls, [_diag("candidate", f"{p['field']}: {p['message']}") for p in problems]
    if not _is_graph(after):
        return controls, [
            _diag("candidate", "The edits leave a graph in which a node lacks class_type or inputs")
        ]
    prior = before if _is_graph(before) else None
    eligible = eligible_sources(after)
    was = eligible_sources(prior) if prior is not None else {}
    asked = _explicit_rows(ctx.requested_controls, basis_controls)
    wanted = _requested_rows(changes)
    current = {row["path"]: row for row in controls.get("randomness", [])}
    diags: list[Diagnostic] = []
    for ptr in wanted:
        if ptr not in eligible:
            diags.append(
                _diag(
                    "candidate",
                    f"{ptr} is not a seed input in the edited workflow, "
                    "so it cannot be a randomness source",
                    path=ptr,
                )
            )

    rows: list[Object] = []
    for ptr in [*current, *sorted(set(eligible) - set(current))]:
        if ptr not in eligible:
            continue  # Obsolete: the edit removed or reshaped its node.
        value = eligible[ptr]
        row = dict(current.get(ptr) or {"path": ptr, "policy": "fixed", "start": value})
        if ptr in current and ptr in was and was[ptr] != value:
            row["start"] = value  # An edited seed becomes the start unless the builder says so.
        for key in ("policy", "start"):
            if key in asked.get(ptr, {}):
                row[key] = asked[ptr][key]
            if key not in wanted.get(ptr, {}):
                continue
            if key in asked.get(ptr, {}) and asked[ptr][key] != wanted[ptr][key]:
                diags.append(
                    _diag(
                        "candidate",
                        f"Requested {key} for {ptr} must be kept: {asked[ptr][key]}",
                        path=ptr,
                    )
                )
            else:
                row[key] = wanted[ptr][key]
        rows.append(row)

    frozen = list(
        dict.fromkeys(
            [
                *_pointer_list((basis_controls or {}).get("frozen")),
                *_pointer_list(controls.get("frozen")),
                *_pointer_list(changes.get("frozen")),
                *_pointer_list(ctx.requested_controls.get("frozen")),
            ]
        )
    )

    images: dict[str, str] = {
        str(node): name
        for node, name in binding_map(controls).items()
        if loads_media(after, str(node))
    }
    for node, name in changes.get("images", {}).items():
        node = str(node)
        if problem := _loader_problem(after, node):
            diags.append(_diag("candidate", problem, node=node))
        elif name not in ctx.inputs:
            diags.append(_binding_objection(ctx, after, node, name))
        else:
            images[node] = name
    if diags:
        return controls, diags

    try:
        result: Object = {"randomness": rows, "frozen": frozen, **media_controls(after, images)}
    except ValueError as exc:
        return controls, [_diag("candidate", str(exc))]
    checked, _, _ = _controls(after, prior, result, ctx, controls, applying=True)
    found = [d for d in checked if d.category == "candidate"]
    return (controls, found) if found else (result, [])


async def apply_edits(
    ctx: Context,
    candidate: Path,
    edits: list[Object],
    controls: Object,
    changes: Object | None = None,
    basis: Basis | None = None,
) -> tuple[Object, list[Diagnostic]]:
    """Apply RFC 6902 operations in order. Nothing is written unless everything holds.

    The basis is the parent whose controls Studio copied into the request. Requested
    randomness rows identical to the parent's are inherited rather than explicit.

    Exact edits (no changes) require operations and check the supplied controls without
    reconciling them. Delegated work passes changes, possibly empty, with operations that
    may also be empty, and receives the controls reconciled with the edited graph.
    """
    try:
        before = _read_json(candidate)
    except (OSError, ValueError) as exc:
        return controls, [_diag("candidate", f"Cannot read candidate: {exc}", path=str(candidate))]
    if edits or changes is None:
        problems = _patch_shape(edits, "edits")
        if problems:
            first = problems[0]
            return controls, [_diag("candidate", first["message"], field=first["field"])]
    after, found = _patched(before, edits)
    if not found:
        if changes is None:
            found = _fit(after, controls)
            reconciled = controls
        else:
            reconciled, found = _reconcile(
                ctx, before, after, controls, changes, basis.controls if basis else None
            )
    if found:
        return controls, found
    if edits:
        candidate.write_text(_canonical(after), encoding="utf-8")
    return reconciled, []


# ---------------------------------------------------------------- validate


def _load_graph(path: Path) -> tuple[dict[str, Any] | None, list[Diagnostic]]:
    try:
        doc = _read_json(path)
    except OSError as exc:
        return None, [_diag("candidate", f"Cannot read candidate: {exc}")]
    except ValueError as exc:
        return None, [_diag("candidate", f"Candidate is not valid JSON: {exc}")]
    if isinstance(doc, dict) and "nodes" in doc and "links" in doc:
        return None, [
            _diag("candidate", "Candidate is a UI save; API JSON is required (convert it)")
        ]
    if not isinstance(doc, dict) or not doc:
        return None, [_diag("candidate", "API JSON must be an object of node IDs")]
    out: list[Diagnostic] = []
    for nid, node in doc.items():
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("class_type"), str)
            or not isinstance(node.get("inputs"), dict)
        ):
            out.append(_diag("candidate", f"Node {nid} needs class_type and inputs", node=nid))
    return (None, out) if out else (doc, [])


def _saver_ancestors(graph: Object) -> dict[str, set[str]]:
    """Trace declared links only. A path does not establish visual influence."""
    result: dict[str, set[str]] = {}
    for node, definition in graph.items():
        if definition["class_type"] not in SAVER_KINDS:
            continue
        seen: set[str] = set()
        pending = [node]
        while pending:
            current = pending.pop()
            if current in seen or current not in graph:
                continue
            seen.add(current)
            pending.extend(
                str(value[0]) for value in graph[current]["inputs"].values() if _is_link(value)
            )
        result[node] = seen
    return result


def saver_inputs(graph: Object, bindings: dict[str, str]) -> dict[str, list[str]]:
    return {
        saver: sorted({bindings[node] for node in ancestors if node in bindings})
        for saver, ancestors in _saver_ancestors(graph).items()
    }


def disconnected_inputs(graph: Object, controls: Object, inputs: Bindings) -> list[str]:
    """Warn only about bound loaders absent from every managed saver's ancestry."""
    bindings = {n: key for n, key in binding_map(controls).items() if key in inputs}
    if not bindings:
        return []
    saved = _saver_ancestors(graph)
    if not saved:
        return []
    connected = set().union(*saved.values())
    return [
        f"Input {key!r} at loader {node} has no link path to any SaveImage or SaveVideo."
        for node, key in bindings.items()
        if node not in connected
    ]


def links(
    graph: dict[str, Any], info: dict[str, Any] | None
) -> tuple[list[Diagnostic], list[Diagnostic]]:
    """Returns (link diagnostics, cycle diagnostics)."""
    info = info or {}
    diags: list[Diagnostic] = []
    edges: dict[str, set[str]] = {n: set() for n in graph}
    typed: list[tuple[str, str, list[Any]]] = []
    for nid, node in graph.items():
        for name, value in node["inputs"].items():
            if not _is_link(value):
                continue
            src = str(value[0])
            if src not in graph:
                diags.append(
                    _diag(
                        "candidate",
                        f"Node {nid} input {name} links to missing node {src}",
                        node=nid,
                        input=name,
                    )
                )
                continue
            edges[nid].add(src)
            outputs = info.get(graph[src]["class_type"], {}).get("output")
            if isinstance(outputs, list):
                if value[1] < 0 or value[1] >= len(outputs):
                    diags.append(
                        _diag(
                            "candidate",
                            f"Node {nid} input {name} uses output {value[1]} of node {src}, "
                            f"which has {len(outputs)}",
                            node=nid,
                            input=name,
                        )
                    )
                else:
                    typed.append((nid, name, value))
    cycles, order = _cycles(edges)
    # Sources resolve before their consumers, so each output is computed once.
    known: dict[tuple[str, int], set[str] | None] = {}
    for nid in order:
        _carry(graph, info, known, nid)
    for nid, name, value in typed:
        diags += _link_type(graph, info, known, nid, name, value)
    return diags, cycles


_MATCH = "COMFY_MATCHTYPE_V3"


def _types(text: str) -> set[str]:
    return {t.strip() for t in text.split(",")}


def _template(spec: list[Any] | None) -> tuple[str, set[str]] | None:
    """The template ID and allowed types of a match-type input."""
    if not spec or spec[0] != _MATCH or len(spec) < 2 or not isinstance(spec[1], dict):
        return None
    template = spec[1].get("template")
    if not isinstance(template, dict) or not isinstance(template.get("template_id"), str):
        return None
    allowed = template.get("allowed_types")
    return template["template_id"], _types(allowed) if isinstance(allowed, str) else {"*"}


_Known = dict[tuple[str, int], set[str] | None]


def _peers(
    graph: dict[str, Any], info: dict[str, Any], known: _Known, nid: str, template: str
) -> list[tuple[str, set[str]]]:
    """Linked inputs of a node on one template, in input order, with the types they carry."""
    definition = info.get(graph[nid]["class_type"], {})
    found = []
    for name, value in graph[nid]["inputs"].items():
        spec = _template(_input_spec(definition, name))
        if spec and spec[0] == template and _is_link(value):
            carried = known.get((str(value[0]), value[1]))
            if carried is not None:
                found.append((name, carried))
    return found


def _carry(graph: dict[str, Any], info: dict[str, Any], known: _Known, nid: str) -> None:
    """Record the types each output of a node can carry. None means unknown.

    A match-type output carries what its linked inputs share. Inputs that share
    nothing are reported at the input, so the output stays unknown.
    """
    definition = info.get(graph[nid]["class_type"], {})
    outputs = definition.get("output")
    templates = definition.get("output_matchtypes")
    for index, out in enumerate(outputs if isinstance(outputs, list) else []):
        result: set[str] | None = None
        if isinstance(out, str) and out != _MATCH:
            declared = _types(out)
            result = None if "*" in declared else declared
        elif out == _MATCH and isinstance(templates, list) and index < len(templates):
            for _, carried in _peers(graph, info, known, nid, templates[index]):
                result = carried if result is None else result & carried
            result = result or None
        known[(nid, index)] = result


def _link_type(
    graph: dict[str, Any],
    info: dict[str, Any],
    known: _Known,
    nid: str,
    name: str,
    source: list[Any],
) -> list[Diagnostic]:
    definition = info.get(graph[nid]["class_type"], {})
    spec = _input_spec(definition, name)
    have = known.get((str(source[0]), source[1]))
    if spec is None or have is None or not isinstance(spec[0], str):
        return []
    match = _template(spec)
    if match is None:
        wanted = _types(spec[0])
        message = f"expects {spec[0]}"
    else:
        wanted = match[1]
        message = f"accepts {','.join(sorted(wanted))}"
        # An earlier linked input on the same template fixes the type for this one, even
        # when the template allows any type. Reporting only the later input names a conflict once.
        first = next(iter(_peers(graph, info, known, nid, match[0])), None)
        if first and first[0] != name:
            other, fixed = first
            wanted = fixed if "*" in wanted else wanted & fixed
            message = f"needs {','.join(sorted(wanted)) or 'a type matching input ' + other}"
    if "*" in wanted or have & wanted:
        return []
    return [
        _diag(
            "candidate",
            f"Node {nid} input {name} {message} but is linked to "
            f"{','.join(sorted(have))} from node {source[0]}",
            node=nid,
            input=name,
        )
    ]


def _cycles(edges: dict[str, set[str]]) -> tuple[list[Diagnostic], list[str]]:
    """Cycle diagnostics and the nodes with every source before its consumers."""
    state: dict[str, int] = {}
    found: list[str] = []
    order: list[str] = []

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
                order.append(node)
                stack.pop()

    for n in sorted(edges):
        if n not in state:
            visit(n)
    return [
        _diag("candidate", f"Graph has a cycle through node {n}", node=n)
        for n in sorted(set(found))
    ], order


def _input_spec(node_info: dict[str, Any], name: str) -> list[Any] | None:
    groups = node_info.get("input", {})
    for group in ("required", "optional"):
        spec = groups.get(group, {}).get(name)
        if isinstance(spec, list) and spec:
            return spec
    return None


def _combo_options(spec: list[Any]) -> list[Any] | None:
    if isinstance(spec[0], list):
        return spec[0]
    if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        opts = spec[1].get("options")
        return opts if isinstance(opts, list) else None
    return None


def _named(instruction: str, value: object) -> bool:
    """Allow model names without their directory, version or file extension."""
    if not isinstance(value, str) or not value:
        return False
    names = [value]
    file = Path(value.replace("\\", "/"))
    if file.suffix.lower() in MODEL_EXTENSIONS:
        names.extend([file.name, file.stem])
        family = re.split(r"[-_. ]+v?\d", file.stem, maxsplit=1, flags=re.IGNORECASE)[0]
        if family and family != file.stem:
            names.append(family)
    return any(
        re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-]|\.\w)", instruction, re.IGNORECASE)
        for name in names
    )


def writer_problem(node: Object, definition: Object) -> str | None:
    kind = node["class_type"]
    if kind in SAVER_KINDS:
        if not isinstance(node["inputs"].get("filename_prefix"), str):
            return f"{kind} needs a literal filename_prefix for managed routing."
        if kind == "SaveVideo":
            inputs = node["inputs"]
            schema = definition.get("input", {}).get("required", {})
            for widget, expected in VIDEO_FORMAT.items():
                key = widget.split(".")[-1]
                if key == "encoding" and widget not in inputs:
                    break
                if inputs.get(widget) != expected:
                    return f"Set SaveVideo {widget} to {expected}."
                spec = schema.get(key, [])
                if not spec or spec[0] != "COMFY_DYNAMICCOMBO_V3" or len(spec) < 2:
                    return f"Cannot verify installed SaveVideo {widget}."
                option = next(
                    (x for x in spec[1].get("options", []) if x.get("key") == expected), None
                )
                if not option:
                    return f"Installed SaveVideo does not offer {expected}."
                children = option.get("inputs", {})
                schema = children.get("required", {}) | children.get("optional", {})
            if inputs.keys() - {
                "format",
                "format.codec",
                "format.codec.encoding",
                "filename_prefix",
                "video",
            }:
                return "Unsupported additional SaveVideo fields."
    elif unsupported_writer(
        kind, bool(definition.get("output_node")), "filename_prefix" in node["inputs"]
    ):
        return f"{kind} cannot guarantee stable managed outputs. Use SaveImage or SaveVideo."
    return None


def resources(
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
                _diag(
                    "candidate"
                    if free and not inherited_cls and not _named(ctx.instruction, cls)
                    else "dependency",
                    f"Node {nid} uses {cls}, which is not installed",
                    node=nid,
                    class_type=cls,
                )
            )
            continue
        if problem := writer_problem(node, info[cls]):
            out.append(_diag("candidate", f"Node {nid}: {problem}", node=nid))
        for name in sorted(info[cls].get("input", {}).get("required", {})):
            if name not in node["inputs"]:
                out.append(
                    _diag(
                        "candidate",
                        f"Node {nid} ({cls}) lacks required input {name}",
                        node=nid,
                        input=name,
                    )
                )
        for name, value in sorted(node["inputs"].items()):
            spec_ = _input_spec(info[cls], name)
            if spec_ is None or _is_link(value):
                continue
            options = _combo_options(spec_)
            if options is not None:
                if value in options or (nid in bound_loaders and name == LOADER_WIDGETS.get(cls)):
                    continue
                inherited = isinstance(base, dict) and base.get("inputs", {}).get(name) == value
                out.append(
                    _diag(
                        "candidate"
                        if free and not inherited and not _named(ctx.instruction, value)
                        else "dependency",
                        f"Node {nid} input {name}={value!r} is not among installed choices",
                        node=nid,
                        input=name,
                        value=value,
                    )
                )
                continue
            out += _bounds(nid, name, value, spec_)
    return out


def _bounds(nid: str, name: str, value: Any, spec: list[Any]) -> list[Diagnostic]:
    kind = spec[0]
    opts = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
    where = {"node": nid, "input": name}
    if kind in ("INT", "FLOAT"):
        ok = (
            _is_int(value)
            if kind == "INT"
            else isinstance(value, (int, float)) and not isinstance(value, bool)
        )
        if not ok:
            return [_diag("candidate", f"Node {nid} input {name} must be {kind}", **where)]
        if "min" in opts and value < opts["min"] or "max" in opts and value > opts["max"]:
            return [
                _diag(
                    "candidate",
                    f"Node {nid} input {name}={value} is outside "
                    f"[{opts.get('min')}, {opts.get('max')}]",
                    **where,
                )
            ]
    elif kind == "BOOLEAN" and not isinstance(value, bool):
        return [_diag("candidate", f"Node {nid} input {name} must be boolean", **where)]
    elif kind == "STRING" and not isinstance(value, str):
        return [_diag("candidate", f"Node {nid} input {name} must be a string", **where)]
    return []


def _is_graph(doc: Any) -> bool:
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


def _pointer_list(section: Any) -> list[str]:
    return [p for p in section if isinstance(p, str)] if isinstance(section, list) else []


def _requested_choices(controls: Object, requested: Object, basis: Object) -> list[Diagnostic]:
    """Delegated work keeps every explicit randomness choice the operator requested."""
    final = {
        item["path"]: item
        for item in controls.get("randomness", [])
        if isinstance(item, dict) and "path" in item
    }
    out: list[Diagnostic] = []
    # Studio copies parent controls into every draft, so only rows that differ from the
    # parent's are explicit. Freezes stay binding through _locks.
    for ptr, want in _explicit_rows(requested, basis).items():
        got = final.get(ptr)
        if got is None:
            out.append(_diag("candidate", f"Requested source {ptr} is missing", path=ptr))
        elif any(got.get(k) != want[k] for k in ("policy", "start") if k in want):
            out.append(
                _diag(
                    "candidate",
                    f"Requested policy and start for {ptr} must be kept: "
                    f"{want.get('policy')} from {want.get('start')}",
                    path=ptr,
                )
            )
    return out


def _locks(
    graph: dict[str, Any],
    basis_graph: dict[str, Any] | None,
    controls: Object,
    basis_controls: Object,
    requested: Object,
) -> list[Diagnostic]:
    """Inherited and requested frozen values survive even when the final controls omit them."""
    final = set(_pointer_list(controls.get("frozen")))
    starts = {
        item["path"]: item["start"]
        for item in requested.get("randomness", [])
        if isinstance(item, dict) and "path" in item and "start" in item
    }
    out: list[Diagnostic] = []
    requested_frozen = _pointer_list(requested.get("frozen"))
    origins = {p: "final" for p in final}
    origins |= {p: "requested" for p in requested_frozen}
    origins |= {p: "inherited" for p in _pointer_list(basis_controls.get("frozen"))}
    if basis_graph is not None:
        for ptr in frozen_sources(basis_graph, origins):
            origins.setdefault(ptr, "linked")
    for ptr, origin in origins.items():
        if ptr not in final and origin != "linked":
            out.append(_diag("candidate", f"Keep {origin} frozen input {ptr}", path=ptr))
        value = _resolve(graph, ptr)
        if value is _MISSING:
            if ptr not in final:
                out.append(_diag("candidate", f"Frozen input {ptr} was removed", path=ptr))
            continue
        expected = starts.get(ptr, _MISSING) if origin == "requested" else _MISSING
        if expected is _MISSING and basis_graph is not None:
            expected = _resolve(basis_graph, ptr)
        if expected is not _MISSING and expected != value:
            out.append(
                _diag(
                    "candidate",
                    f"Frozen input {ptr} changed from {expected!r} to {value!r}",
                    path=ptr,
                )
            )
    return out


def seed_checks(
    graph: Object, controls: Object, basis_graph: Object | None = None
) -> tuple[list[Diagnostic], set[str]]:
    """Check control rows before validation or execution, returning protected literals."""
    diags: list[Diagnostic] = []
    blockers: list[str] = []
    eligible = eligible_sources(graph, blockers)
    diags.extend(_diag("candidate", problem) for problem in blockers)
    frozen = controls.get("frozen", [])
    locked = frozen_sources(graph, frozen)
    for ptr in frozen:
        if _resolve(graph, ptr) is _MISSING:
            diags.append(_diag("candidate", f"Frozen input {ptr} does not exist", path=ptr))
    inherited = eligible_sources(basis_graph) if basis_graph is not None else {}
    declared = {item["path"] for item in controls.get("randomness", [])}
    for ptr in sorted(eligible.keys() - declared - locked):
        if basis_graph is not None and ptr not in inherited:
            message = f"Source {ptr} was added by the edit. Update controls with its policy"
        else:
            message = f"Source {ptr} has no policy in controls"
        diags.append(_diag("candidate", message, path=ptr))
    for item in controls.get("randomness", []):
        ptr = item["path"]
        value = _resolve(graph, ptr)
        if value is _MISSING:
            diags.append(_diag("candidate", f"Randomness source {ptr} does not exist", path=ptr))
            continue
        if ptr not in eligible:
            diags.append(
                _diag(
                    "candidate",
                    f"{ptr} is not a seed input, so it cannot be a randomness source",
                    path=ptr,
                )
            )
            continue
        before = _MISSING if basis_graph is None else _resolve(basis_graph, ptr)
        if before is not _MISSING and before != value and item["start"] != value:
            diags.append(
                _diag("candidate", f"Edited seed {ptr} disagrees with the requested start value.")
            )
        if ptr in locked:
            if item["policy"] != "fixed":
                diags.append(_diag("candidate", f"Frozen source {ptr} cannot vary independently"))
            elif item["start"] != value:
                diags.append(_diag("candidate", f"Frozen value at {ptr} must remain unchanged"))
    return diags, locked


def _controls(
    graph: dict[str, Any],
    basis_graph: dict[str, Any] | None,
    controls: Object,
    ctx: Context,
    basis_controls: Object | None = None,
    *,
    applying: bool = False,
) -> tuple[list[Diagnostic], list[str], list[str]]:
    """Returns (diagnostics, checked, deferred) for the control document."""
    diags: list[Diagnostic] = []
    deferred: list[str] = []
    shape = _controls_shape(controls)
    for problem in shape:
        diags.append(_diag("candidate", f"{problem['field']}: {problem['message']}"))
    if shape:
        return diags, ["controls"], deferred
    checked = ["controls", "frozen values", "shared sources"]
    seed_issues, _ = seed_checks(graph, controls, basis_graph)
    diags.extend(seed_issues)
    requested = ctx.requested_controls
    diags += _locks(graph, basis_graph, controls, basis_controls or {}, requested)
    if ctx.source_kind == "instruction" and not applying:
        diags += _requested_choices(controls, requested, basis_controls or {})
    try:
        check_declarations(graph, controls)
    except ValueError as exc:
        diags.append(_diag("candidate", str(exc)))
    images = binding_map(controls)
    if images:
        checked.append("media bindings")
        for loader, binding in sorted(images.items()):
            node = graph.get(str(loader))
            if node is None or not loads_media(graph, loader):
                diags.append(
                    _diag(
                        "candidate",
                        f"Media loader {loader} is not a supported loader",
                        node=loader,
                    )
                )
                continue
            bound = ctx.inputs.get(binding)
            if "slots" in controls and isinstance(bound, list):
                diags.append(
                    _diag(
                        "candidate", f"inputs.{binding}: assign one shared original.", node=loader
                    )
                )
                continue
            if bound is None:
                deferred.append(f"media binding {binding}: no input supplied for node {loader}")
                continue
            try:
                media = SharedMedia(ctx.project_root, ctx.settings)
                value = media.bindings(graph, {loader: binding}, ctx.inputs)[loader]
            except ValueError as exc:
                diags.append(_diag("dependency", str(exc), node=loader))
                continue
            if path := frozen_loader_conflict(graph, controls, loader, value):
                diags.append(
                    _diag("candidate", f"Binding conflicts with frozen {path}", node=loader)
                )
    for key, row in graph.items():
        if row["class_type"] in LOADER_WIDGETS and key not in images:
            diags.append(
                _diag("candidate", f"Bind {row['class_type']} node {key} to an input.", node=key)
            )
    return diags, checked, deferred


async def object_info(url: str) -> tuple[dict[str, Any] | None, str]:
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


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))


async def validate(
    ctx: Context, candidate: Path, basis: Basis | None, controls: Object
) -> Validation:
    """Run every available check; defer the ones needing a live resource."""
    result = Validation()
    graph, diags = _load_graph(candidate)
    result.checked.append("readable API JSON")
    result.diagnostics += diags
    if graph is None:
        result.deferred.append("graph, controls and installed resources: no readable graph")
        return result
    basis_graph: dict[str, Any] | None = None
    if basis is not None:
        try:
            loaded = _read_json(basis.artifact)
        except (OSError, ValueError):
            loaded = None
        if _is_graph(loaded):
            basis_graph = loaded
        else:
            result.deferred.append("inherited values: basis artifact unreadable")

    info: dict[str, Any] | None = None
    url = str(ctx.settings.get("comfyui_url") or DEFAULT_URL)
    if ctx.stop.is_set():
        result.deferred.append("installed nodes and resources: stopped before contacting ComfyUI")
    else:
        info, reason = await object_info(url)
        if info is None:
            result.deferred.append(f"installed nodes and resources: ComfyUI unreachable ({reason})")
            result.diagnostics.append(
                _diag("infrastructure", f"ComfyUI at {url} did not provide object_info: {reason}")
            )

    link_diags, cycle_diags = links(graph, info)
    result.checked += ["graph structure", "links", "cycles"]
    result.diagnostics += link_diags + cycle_diags

    control_diags, checked, deferred = _controls(
        graph, basis_graph, controls, ctx, basis.controls if basis else None
    )
    result.diagnostics += control_diags
    result.checked += checked
    result.deferred += deferred
    if not (link_diags or cycle_diags or control_diags):
        result.warnings.extend(disconnected_inputs(graph, controls, ctx.inputs))

    if info is not None:
        bound = (
            set()
            if _controls_shape(controls)
            else {str(n) for n, b in binding_map(controls).items() if b in ctx.inputs}
        )
        result.checked += ["installed nodes", "installed resources", "input bounds"]
        result.diagnostics += resources(ctx, graph, info, basis_graph, bound)

    if "slots" in controls and not control_diags and not deferred and not ctx.stop.is_set():
        try:
            await verify_bindings(graph, controls, ctx.inputs, ctx.stop, full=False)
        except BindingProblem as exc:
            result.diagnostics.append(_diag(exc.category, str(exc), issue=exc.issue))
    result.checked = _unique(result.checked)
    return result
