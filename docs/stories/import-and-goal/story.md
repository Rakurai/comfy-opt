# Import an image workflow and define its goal

## Outcome

A user can preserve an original ComfyUI workflow, inspect its editable inputs and describe a goal in one `goal.yaml`. The committed target can be reused across experiments.

## Behavior

- **Import.** `comfy-opt import <workflow.json> <target>` converts a UI-format workflow to API format without prompting. It needs a live ComfyUI: widget values are named and ordered from the node catalog. Muted nodes are dropped, bypassed nodes are rewired through, and reroute and primitive nodes are resolved. A construct that cannot be converted faithfully (subgraphs, group nodes, node types missing from the catalog) fails with a structured error naming the node. If ComfyUI is unreachable, import fails with a typed error and writes nothing.
- **Preservation.** The original workflow is stored unchanged. The API-format template is the mutable copy.
- **Decomposition.** Every input that is not a connection becomes a value in a surface file. Surfaces are grouped into a small set of human-scannable files, each surfaced node in exactly one file, with a fallback file for unrecognized node types.
- **Target.** Import creates the target as a git repository with a clean baseline commit, writes optimus's manifest and policy declaring the surfaces directory and the template as surface entries, and ignores the output directory.
- **Setup brief.** Explain how to inspect the template and surfaces, author the goal, record freezes and bind reference images.
- **Goal spec.** The goal declares task type (image), weighted axes as relative ratios, required, optional and forbidden elements, pinned inputs and named input slots. Weights normalize at load; axis names must be unique. Unknown keys are rejected.
- **Pins and freezes.** Inputs are tunable by default. A goal pin supplies the value even for a frozen input. Policy records freezes by node and input key.
- **Reference bindings.** A bindings file maps each declared input slot to a reference image and an operator-supplied purpose. Loading reports a slot with no binding, a binding for an undeclared slot, and a missing image file.
- **Checks at import.** Report goal, template, surface, primary metric and input reference findings alongside the written target. Drivers inspect findings even on successful exit.
- **Seed inputs at import.** Report each editable seed input of the converted template as a `node_id` and `key` pair (`seed_inputs`), so a driver can pin them all.

## Acceptance criteria

- Importing a representative text-to-image UI workflow against a live ComfyUI yields a committed target whose template submits successfully to ComfyUI.
- Unchanged source bytes are preserved; every non-connection input in the template appears in exactly one surface file; no connection input appears in any.
- Each unsupported construct above fails import with an error naming the node, and leaves no partial target.
- Import with ComfyUI unreachable fails with a typed error and creates nothing.
- Weights normalize to one. Duplicate axis names and unknown goal keys are rejected.
- Report a pin or freeze naming a missing node or key. A valid freeze leaves other keys on the same node tunable.
- Bindings load reports each of the three failure cases above.

## Scope boundaries

Import accepts UI-format image workflows. Proposed edits are checked during optimization. Export owns the return trip to ComfyUI.

## Open questions

None for import.
