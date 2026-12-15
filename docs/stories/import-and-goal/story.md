# Import, decomposition, goal and trust partition

## Outcome

A user imports a UI-format image workflow and gets a committed experiment target: the original preserved, a mutable API-format template, grouped surface files that show every tunable parameter, and a setup brief. They describe what good looks like in a goal spec, with confidential content kept in a gitignored sidecar, and can pin or freeze parameters. A consumer can declare input slots in the goal and bind each to a reference image. The target is ready for the optimizer to run on, once the walking skeleton lands.

## Behavior

- **Import.** `comfy-opt import <workflow.json> <target>` converts a UI-format workflow to API format without prompting. It needs a live ComfyUI: widget values are named and ordered from the node catalog. Muted nodes are dropped, bypassed nodes are rewired through, and reroute and primitive nodes are resolved. A construct that cannot be converted faithfully (subgraphs, group nodes, node types missing from the catalog) fails with a structured error naming the node. If ComfyUI is unreachable, import fails with a typed error and writes nothing.
- **Preservation.** The original workflow is stored unchanged. The API-format template is the mutable copy.
- **Decomposition.** Every input that is not a connection becomes a value in a surface file. Surfaces are grouped into a small set of human-scannable files, each surfaced node in exactly one file, with a fallback file for unrecognized node types. `comfy-opt decompose` refreshes the surfaces later. Re-decomposing a target that already has chain history is undefined.
- **Target.** Import creates the target as a git repository with a clean baseline commit, writes optimus's manifest and policy declaring the surfaces directory and the template as surface entries, and gitignores the trusted sidecar and the output directory.
- **Setup brief.** Import writes a brief that tells an agent or careful user how to inspect the template and surfaces, author the goal spec, set freezes, author the trusted sidecar and write the bindings file. comfy-opt detects no model family and guesses no defaults.
- **Goal spec.** The goal declares task type (image), weighted axes as relative ratios, required, optional and forbidden elements, pinned inputs and named input slots. Weights normalize at load; axis names must be unique. Unknown top-level keys are kept as non-trusted context.
- **Trust partition.** Confidential fields load from a gitignored sidecar into a trusted half; only the non-trusted half is available to frontier roles. Confidential values appear in surfaces and prompts as `{{name}}` references. Trusted pinned values live in the sidecar.
- **Pins and freezes.** Everything surfaced is tunable by default. Freezes name node and key pairs in policy at key granularity. A goal pin overrides a freeze. A pin or freeze naming a node or key that does not exist is reported.
- **Reference bindings.** A bindings file maps each declared input slot to a reference image and an operator-supplied purpose. Loading reports a slot with no binding, a binding for an undeclared slot, and a missing image file.
- **Checks at import.** Import runs the checks that need only committed files and reports findings without discarding what it wrote: the goal parses, surfaces agree with the template, freeze and pin references are real, a primary metric names a declared axis, and a long prose value in a top-level extra draws a warning.

## Acceptance criteria

- Importing a representative text-to-image UI workflow against a live ComfyUI yields a committed target whose template submits successfully to ComfyUI.
- Unchanged source bytes are preserved; every non-connection input in the template appears in exactly one surface file; no connection input appears in any.
- Each unsupported construct above fails import with an error naming the node, and leaves no partial target.
- Import with ComfyUI unreachable fails with a typed error and creates nothing.
- A goal with unnormalized weights loads with weights summing to one; duplicate axis names are rejected; unknown top-level keys are retained as non-trusted context.
- With a sidecar present, trusted fields are absent from the non-trusted half, and the sidecar is gitignored. Without a sidecar, there is no trusted half.
- Precedence is pin, then freeze, then tunable, verified at key granularity.
- Bindings load reports each of the three failure cases above.
- Routine tests run offline against a recorded or faked node catalog.

## Scope boundaries

- UI-format import only. A workflow drafted in API format is rejected until a consumer reports it needs otherwise.
- Image workflows only; video goals wait for the video feature.
- The target does not pass optimus's scaffold check yet: the adapter that performs the check arrives with the walking skeleton. The target carries no runner or evaluator scripts, because the plugin runner and evaluator are adapter modules.
- The template round-trip check belongs to the export feature.
- Substitution of `{{name}}` values at submission, output redaction and the audit log belong to later features. Uploading reference images belongs to the walking skeleton.

## Open questions

- None blocking. The experiment target sharing a consumer's repository is decided when the optimizer first runs against such a target.
