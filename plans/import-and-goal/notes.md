# Notes: import-and-goal

## Slice 1: node-catalog shape is assumed until the live smoke import

No recorded `get_node_info` output exists (the feasibility spike probed only the tool list). Slice 1 therefore designs `ui_to_api` against a catalog value type and leaves the facade's reading of the tool output as the one unverified step.

Catalog value (`comfy_opt.core.catalog`): per class type, an ordered tuple of inputs, each `widget` or `link`, plus a `control_after_generate` flag on widgets followed by a UI-only control slot in `widgets_values`. The order is the order the UI lays widgets out.

Assumed facade input: the tool's text result is the JSON of ComfyUI's `/object_info` entries (`{class_type: {"input": {"required": {...}, "optional": {...}}, "input_order": {...}, ...}}`), filtered by case-insensitive substring on the requested type. Rules the facade applies to each input:

- A list type (`[["a", "b"]]`) or `COMBO`, or `INT`, `FLOAT`, `STRING`, `BOOLEAN`, is a widget; any other type, and any type with `forceInput: true`, is a link.
- Order is `input_order` when present (required then optional), else declaration order, required then optional.
- `control_after_generate` is true when the input's options say so.
- A matching entry without `input` (the summarized listing returned when more than 20 types match) is an error, not an empty node.

What the engineer's live smoke import should confirm: the tool's output matches this shape; seed inputs report `control_after_generate`; widget order matches a saved workflow's `widgets_values`; ComfyUI down surfaces as a tool error. A mismatch lands in the facade parser alone. If the live shape is richer than assumed, record a real sample under `tests/fixtures/` and keep the facade assertions.
