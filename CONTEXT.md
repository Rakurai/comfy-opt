# comfy-opt

An optimus [[PlatformAdapter]] for ComfyUI workflows. Optimus owns the loop; comfy-opt owns what is specific to ComfyUI: rendering a workflow, scoring its images and telling the builder what is installed. Its `core/` code is kept free of optimus imports for testability, not as a separate product surface.

## Language

**Operation**:
Changing the workflow and measuring the result. A single request makes one **Try**; an experiment makes several. Every request, whether it creates, edits or only renders again, is the same operation.
_Avoid_: iteration, generation, population.

**Try**:
Optimus's unit: one commit holding the edit, the rendered output reference and, when a goal exists, the score. A repair runs again as a new attempt of the same try. Optimus owns its other vocabulary (builder conversation, attempt, check, repair turn, constraint, eligible, measured parent, abandon, halt, evidence reference); comfy-opt uses it as optimus defines it.

**Workflow**:
`workflow.json` at the project root, in ComfyUI API format. The one file the builder edits and the runner submits.
_Avoid_: template, surface, graph (as a file name).

**UI workflow**:
LiteGraph JSON saved by ComfyUI's web UI. Never edited; `comfy-opt import` converts it to a **Workflow**.

**Frozen input**:
A `{node_id, key}` pair listed in the policy's `tuning.frozen`. Frozen means only that the builder may not change it.

**Seed input**:
An integer workflow input named `seed`, `noise_seed` or `rand_seed` (case-insensitive) or marked `control_after_generate` by the node catalog.

**Seed replica**:
One render of the workflow. Replica 1 submits the workflow's values; replicas 2 to N change only the seed inputs, each derived from the stored value and the replica index. Replicas are not distinct candidates.
_Avoid_: candidate, generation, individual.

**Batch**:
The seed replicas of one try.

**Dedupe group**:
Replica outputs with the same `sha256`. The evaluator judges each group once.

**Project image**:
A file in the project, such as `input/photo.png`, that an image-loader node's `image` names. The runner uploads it when the workflow runs.

**Goal**:
`goal.yaml`, supplied by the operator: `task_type`, weighted **Goal axes**, and required, optional and forbidden elements. Without one, images are retained unscored.

**Goal axis**:
An operator-declared evaluation dimension: name, description and weight. Weights are normalized to sum to 1.
_Avoid_: dimension, metric.

**Visual analyst**:
The model-backed image critic inside the plugin evaluator. It scores each axis and detects each element, in observable-image language only. Configured by `platform_policy.analyst`, keyed by `COMFY_OPT_ANALYST_API_KEY`. Not an optimus role.
_Avoid_: "analyst" as a role name.

**Analyst skipped**:
No analyst ran: no goal, no endpoint or no key. The result is `unjudged` and the images are kept.

**Plugin runner / Plugin evaluator**:
The two stages the adapter runs for every execution, as modules `comfy_opt.runner` and `comfy_opt.evaluator`. The runner submits and collects; the evaluator measures and scores.
_Avoid_: "evaluator" alone.

**Output check**:
A required element's `present` verdict or a forbidden element's `absent` verdict, named `required.<element>` or `forbidden.<element>`, aggregated over a batch as `passed`, `failed` or `unverified`. Evidence, not a gate (ADR-0019). Optimus decides what a constraint excludes.
_Avoid_: bare "check", gate, threshold.

**Check**:
Optimus's stage that inspects a proposed edit before it renders. comfy-opt's objections name a frozen input changed, a missing project image, a UI-format workflow, or something ComfyUI lacks.

**Feedback**:
Text in the evaluation result that optimus shows the next try: per image the blend, each weak axis with its rationale, each failed element, then the improvement pressure.

**Results manifest**:
`manifest.json` in a run directory: every expected output with identity, file, scores, metrics, missing evidence and checks, plus aggregates and the evaluator identity. Numbers and statuses are kept apart from prose. Additive-only after first release.

**Status file**:
`status.json` in a run directory: `running`, `complete` or `failed`, replaced atomically.

**Run directory**:
Where one run's status, manifest and outputs live: optimus's assigned leaf under `clo/output/` in an optimization, or `clo/output/evaluations/<run id>` for `clo evaluate`.

**Objective metrics**:
Five deterministic Pillow measures of each decoded output: `sharpness`, `luminance_mean`, `luminance_std`, `clipped_dark`, `clipped_bright` (`metrics-1`). Evidence beside the scores, never in the blend.

**Missing evidence**:
A per-output list of `{kind, target}` naming evidence an output lacks. Kinds: `replica_failed`, `analyst_not_configured`, `analyst_unavailable`, `analyst_malformed`, `not_judged`.

**Evaluator identity**:
The manifest's `{version, kind, components}`: identifiers only, never a URL, key or free text.

**Output-space constraint**:
The analyst's prose describes observable media only, never workflow language. Set by its prompt, not enforced by its schema.

**Improvement pressure**:
The analyst's forward-looking hint in observable-image language: what direction would help. Not an edit.

**`has_comparable_output`**:
The adapter's answer to whether a run can be scored: true when no run-level fault was recorded and at least one replica decoded.

**Scaffold check**:
Optimus's `clo scaffold-check` calling the adapter's probe: ComfyUI reachable, the workflow coherent, freeze references real, declared model files installed. Read-only; never at the start of a run.

**ComfyUI graph-shape check**:
The MCP server's structural check of an API workflow against ComfyUI's node catalog. Not ours; always called by that name, never "validation".

**Live ComfyUI**:
A running ComfyUI reachable over HTTP at `COMFYUI_URL`. Required throughout; comfy-opt duplicates nothing ComfyUI exposes.

**MCP server**:
The `comfyui-mcp` npm package, pinned by ADR-0008 and reached only through the facade. Upstream facts are in `docs/primer-comfyui-mcp.md`.

**PlatformAdapter**:
The optimus Protocol that bundles platform components. `ComfyOptPlatformAdapter` subclasses [[BasePlatformAdapter]].

## Relationships

- A **Try** renders one **Workflow** as one **Batch** of **Seed replicas**.
- The **Plugin runner** submits to **Live ComfyUI** and the **Plugin evaluator** scores what it collected.
- Optimus asks `has_comparable_output` to score a run or treat it as failed.
- The **Goal** and the **Workflow** live in the project, not in comfy-opt.

## Disambiguation rules

- "candidate", "generation", "population", "template", "surface": do not use. Optimus is a single linear chain; the workflow is one file.
- "evaluator" is the **Plugin evaluator**; optimus has no evaluator role.
- "passed" is not about comparability; that is `has_comparable_output`.
- Bare "validate" is banned unless qualified: **Scaffold check**, a schema parse (`model_validate` at load), or the **ComfyUI graph-shape check**.
