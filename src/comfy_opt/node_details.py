"""Project active inputs and the adapter's media constraints onto exact node matches."""

from loam.adapter import Object

from comfy_opt.shared import LOADER_WIDGETS, SAVER_KINDS, VIDEO_FORMAT


def managed(name: str, node: Object) -> Object:
    if name in LOADER_WIDGETS:
        return {"binding": LOADER_WIDGETS[name], "requires": "Bind this node ID to supplied media."}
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
    if (
        node.get("output_node")
        or "filename_prefix" in node.get("input_required", {})
        or "filename_prefix" in node.get("input_optional", {})
        or "filename_prefix" in node.get("input", {}).get("required", {})
        or "save" in name.lower()
    ):
        rules["output"] = "Unsupported managed saver. Use SaveImage or SaveVideo."
        rules["SaveVideo"] = VIDEO_FORMAT
    if "load" in name.lower() or "file" in name.lower():
        rules["binding"] = (
            "No managed media binding. Use LoadImage or LoadVideo for supplied media."
        )
    return rules


def active_inputs(detail: Object, selection: dict[str, str]) -> Object:
    fields: Object = {}
    unresolved = []
    seen = set()

    def visit(row: Object) -> None:
        name = row["name"]
        field: Object = {"type": row["type"], "required": row.get("required")}
        fields[name] = field
        if row.get("autogrow"):
            field.update(
                wire_as=row["wire_as"], slots=row["slots"], element_type=row["element_type"]
            )
        elif row.get("selection_keys") or row["type"] == "COMFY_DYNAMICCOMBO_V3":
            seen.add(name)
            keys = row.get("selection_keys", [])
            field["choices"] = keys[:25]
            if len(keys) > 25:
                field["total"] = len(keys)
            value = selection.get(name)
            option = next(
                (item for item in row.get("dynamic_options", []) if item["key"] == value), None
            )
            if option is None:
                unresolved.append(name)
                return
            field["selected"] = value
            for child in option["inputs"]:
                visit(child)
        elif row.get("choices"):
            field["choices"] = row["choices"][:25]
        elif row["type"] == "COMFY_AUTOGROW_V3":
            unresolved.append(name)

    for row in detail["inputs"]:
        if detail["id"] == "SaveVideo" and row["name"] == "codec":
            continue
        visit(row)
    result: Object = {"inputs": fields}
    if unresolved or selection.keys() - seen:
        result["unresolved"] = unresolved + sorted(selection.keys() - seen)
        result["hint"] = (
            "Repeat node_info with selection mapping active input names to offered keys."
        )
    return result
