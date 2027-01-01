"""Project active inputs and the adapter's media constraints onto exact node matches."""

from loam.adapter import Object

from comfy_opt.shared import LOADER_WIDGETS, SAVER_KINDS, VIDEO_FORMAT, unsupported_writer


def managed(name: str, node: Object) -> Object:
    if name in SAVER_KINDS:
        return {
            "saver": SAVER_KINDS[name],
            "requires": "Literal filename_prefix",
            **(
                {"settings": VIDEO_FORMAT, "optional": ["format.codec.encoding"]}
                if name == "SaveVideo"
                else {}
            ),
        }
    rules: Object = {}
    raw = node.get("input", {})
    required = raw.get("required", node.get("input_required", {}))
    optional = raw.get("optional", node.get("input_optional", {}))
    if unsupported_writer(name, bool(node.get("output_node")), "filename_prefix" in required):
        rules["output"] = (
            "Unsupported output. Managed validation rejects this node even with a "
            "downstream saver. "
            "Use SaveImage or SaveVideo for outputs."
        )
        rules["SaveVideo"] = VIDEO_FORMAT
    elif unsupported_writer(name, False, "filename_prefix" in optional):
        rules["output"] = "Using filename_prefix here fails managed validation."
    elif "output_node" not in node and unsupported_writer(name, True, False):
        rules["output"] = "Output status unknown. Check candidate validation."
    if name in LOADER_WIDGETS:
        rules.update(binding=LOADER_WIDGETS[name], requires="Bind this node ID to supplied media.")
    elif "load" in name.lower() or "file" in name.lower():
        rules["binding"] = (
            "No managed media binding. Use LoadImage or LoadVideo for supplied media."
        )
    return rules


def _choices(
    field: Object, row: Object, values: list[object], spec: list[object], verbose: bool
) -> None:
    total = row.get("choices_total", len(values))
    if verbose and row.get("choices_truncated") and spec:
        # The official CLI caps even nested enums. Artokun provides the full installed spec.
        options = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        full = spec[0] if isinstance(spec[0], list) else options.get("options")
        if isinstance(full, list) and len(full) == total and full[: len(values)] == values:
            values = full
    shown = values if verbose else values[:25]
    field["choices"] = shown
    if total > len(shown):
        field.update(
            total=total,
            truncated=True,
            hint="Full choices unavailable." if verbose else "Repeat node_info with verbose=true.",
        )


def active_inputs(
    detail: Object,
    selection: dict[str, str],
    *,
    verbose: bool = False,
    schema: Object | None = None,
) -> Object:
    fields: Object = {}
    unresolved = []
    seen = set()

    def visit(row: Object, raw: Object, prefix: str = "") -> None:
        name = row["name"]
        local = name.removeprefix(prefix)
        spec = raw.get("required", {}).get(local) or raw.get("optional", {}).get(local, [])
        field: Object = {"type": row["type"], "required": row.get("required")}
        fields[name] = field
        if row.get("autogrow"):
            field.update(
                wire_as=row["wire_as"], slots=row["slots"], element_type=row["element_type"]
            )
        elif row.get("selection_keys") or row["type"] == "COMFY_DYNAMICCOMBO_V3":
            seen.add(name)
            keys = row.get("selection_keys", [])
            _choices(field, {}, keys, [], verbose)
            value = selection.get(name)
            option = next(
                (item for item in row.get("dynamic_options", []) if item["key"] == value), None
            )
            if option is None:
                unresolved.append(name)
                return
            field["selected"] = value
            options = (
                spec[1].get("options", []) if len(spec) > 1 and isinstance(spec[1], dict) else []
            )
            children: Object = next(
                (o["inputs"] for o in options if isinstance(o, dict) and o.get("key") == value), {}
            )
            for child in option["inputs"]:
                visit(child, children, name + ".")
        elif row.get("choices"):
            _choices(field, row, row["choices"], spec, verbose)
        elif row["type"] == "COMFY_AUTOGROW_V3":
            unresolved.append(name)

    for row in detail["inputs"]:
        if detail["id"] == "SaveVideo" and row["name"] == "codec":
            continue
        visit(row, schema or {})
    result: Object = {"inputs": fields}
    if unresolved or selection.keys() - seen:
        result["unresolved"] = unresolved + sorted(selection.keys() - seen)
        result["hint"] = (
            "Repeat node_info with selection mapping active input names to offered keys."
        )
    return result
