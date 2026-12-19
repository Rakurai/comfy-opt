# comfy-opt

An optimus [[PlatformAdapter]] for ComfyUI workflows. Optimus owns the loop; comfy-opt owns what is specific to ComfyUI: rendering a workflow, scoring its images and telling the builder what is installed.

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
An integer workflow input that is a random seed, found by its name or by the node catalog's `control_after_generate` mark.

**Seed replica**:
One render of the workflow. Replicas after the first change only the seed inputs. Replicas are not distinct candidates.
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
The model-backed image critic inside the plugin evaluator. It scores each axis and detects each element, in observable-image language only. Not an optimus role.
_Avoid_: "analyst" as a role name.

**Analyst skipped**:
No analyst ran: no goal, no endpoint or no key. The result is `unjudged` and the images are kept.

**Plugin runner / Plugin evaluator**:
The two stages the adapter runs for every execution, as modules `comfy_opt.runner` and `comfy_opt.evaluator`. The runner submits and collects; the evaluator measures and scores.
_Avoid_: "evaluator" alone.

**Output check**:
A required element's `present` verdict or a forbidden element's `absent` verdict, named `required.<element>` or `forbidden.<element>`, aggregated over a batch as `passed`, `failed` or `unverified`. Evidence, not a gate. Optimus decides what a constraint excludes.
_Avoid_: bare "check", gate, threshold.

**Check**:
Optimus's stage that inspects a proposed edit before it renders. comfy-opt supplies its objections.

**Feedback**:
Text in the evaluation result that optimus shows the next try: the analyst's notes on each distinct image, in observable-image language.

**Results manifest**:
`manifest.json` in a run directory: every expected output with its identity, file, scores, metrics, missing evidence and checks, plus aggregates and the evaluator identity. Numbers and statuses are kept apart from prose.

**Status file**:
`status.json` in a run directory: whether the run is `running`, `complete` or `failed`.

**Run directory**:
Where one run's status, manifest and outputs live.

**Objective metrics**:
Deterministic Pillow measures of each decoded output. Evidence beside the scores, never in the blend.

**Missing evidence**:
A per-output list of `{kind, target}` naming evidence an output lacks.

**Evaluator identity**:
The manifest's `{version, kind, components}`: identifiers only, never a URL, key or free text.

**Output-space constraint**:
The analyst's prose describes observable media only, never workflow language. Set by its prompt, not enforced by its schema.

**Improvement pressure**:
The analyst's forward-looking hint in observable-image language: what direction would help. Not an edit.

**`has_comparable_output`**:
The adapter's answer to whether a run can be scored: true when no run-level fault was recorded and at least one replica decoded.

**Scaffold check**:
Optimus's `clo scaffold-check` calling the adapter's probe of ComfyUI and the project. Read-only; never at the start of a run.

**Live ComfyUI**:
A running ComfyUI reachable over HTTP at `COMFYUI_URL`. Required throughout; comfy-opt duplicates nothing ComfyUI exposes.

**MCP server**:
The `comfyui-mcp` npm package, reached only through the facade.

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
- Bare "validate" is banned unless qualified: **Scaffold check** or a schema parse (`model_validate` at load).
