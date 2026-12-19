# Convert a workflow and describe a goal

## Outcome

An operator can convert a ComfyUI UI export to the API-format file a project holds, and describe a goal in one `goal.yaml`.

## Behavior

- **Import.** `comfy-opt import <UI.json> --output FILE` converts a UI-format workflow to API format without prompting. It needs a live ComfyUI: widget values are named and ordered from the node catalog. Muted nodes are dropped, bypassed nodes are rewired through, and reroute and primitive nodes are resolved. A construct that cannot be converted faithfully (subgraphs, group nodes, node types missing from the catalog) fails with a structured error naming the node. With ComfyUI unreachable it fails with a typed error. It writes FILE and nothing else, and refuses an existing FILE.
- **Goal.** `goal.yaml` declares task type (image), weighted axes as relative ratios and required, optional and forbidden elements. Weights normalize at load; axis names are unique. Unknown keys are rejected.
- **Freezes.** The policy lists frozen `{node_id, key}` pairs. A frozen input is one the builder may not change.

## Acceptance criteria

- Importing a representative text-to-image UI workflow against a live ComfyUI yields a file ComfyUI accepts.
- Each unsupported construct fails with an error naming the node and leaves no file.
- Import with ComfyUI unreachable fails with a typed error and creates nothing.
- Weights normalize to one. Duplicate axis names and unknown goal keys are rejected.
- A valid freeze leaves other keys on the same node changeable.

## Scope boundaries

Import accepts UI-format image workflows. Proposed edits are checked during optimization. Exporting back to ComfyUI is separate.

## Open questions

None.
