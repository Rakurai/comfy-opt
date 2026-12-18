# comfy-opt

An optimus [[PlatformAdapter]] for ComfyUI workflows. Optimus owns the optimization loop; comfy-opt owns the ComfyUI-specific behavior behind the adapter seams: UI↔API translation, mechanical decomposition into surfaces, the plugin runner and plugin evaluator, and visual evaluation. Its `core/` code is kept free of optimus imports for testability, not as a separate product surface.

## Planned iteration vocabulary

**Iteration** means one intentional execution recorded with its request, workflow versions and evidence. It can stand alone or belong to an optimization run. A **workflow version** describes reusable editable content. Many iterations can share it. A **measurement** describes an existing result and can be added later. See the [identity rules](docs/model.md#planned-execution-identity-and-evidence).

## Language

The following chain terminology describes the existing implementation. The broader iteration meaning above applies to the planned operations.

**Optimus chain**:
A single linear sequence on one git branch, driven by `clo optimize`: a measured baseline, then experiments, each recorded as a measured result or an abandon marker. Optimus owns its vocabulary (experimenter conversation, attempt, check, repair turn, constraint, eligible, measured parent, abandon, halt, evidence reference); comfy-opt uses those terms as optimus's glossary defines them.
_Avoid_: run, generation, population.

**Iteration**:
One experiment in an optimus chain: the experimenter conversation edits the candidate, optimus checks it, the adapter runs and evaluates it (a repair runs again as a new attempt), and optimus records the result. Each attempt evaluates exactly one **Surface configuration**.
_Avoid_: generation, trial.

**Surface configuration**:
The full set of values across `surfaces/*.yaml` at one point in the chain. The thing the experimenter mutates and the runner submits to ComfyUI.
_Avoid_: candidate, individual, genome.

**Seed replica**:
One ComfyUI execution of a **Surface configuration** with one seed-input tuple. The runner produces N replicas per execution (config: `seed_replicas`, default 4) to avoid over-correcting on a single random trial — replicas are not distinct candidates.

**Seed input**:
An INT-typed workflow input whose key name matches `seed | noise_seed | rand_seed` (case-insensitive) or whose catalog entry marks it `control_after_generate`. Detected by the runner; the union of detected seed inputs is the iteration's vary-domain. Each is resolved independently through the seed precedence chain (pin > surface override > runner draw).

**Chain seed**:
The deterministic seed-of-seeds for an optimus chain, derived from the target's first commit and overridable by `platform_config.chain_seed`. Per-input draws are deterministic from the chain seed, the run identity, the replica index and the input. An optimization attempt's run identity is the optimus run and experiment, so a repair keeps its seeds.

**Batch**:
The set of **Seed replicas** evaluated within one **Iteration**. Always shares one **Surface configuration**; varies only seeds.
_Avoid_: generation, population.

**Goal spec**:
`goal.yaml` in the experiment target. Structured description of desired output: `task_type`, an ordered `axes` list of **Goal axes**, `required_elements` / `optional_elements` / `forbidden_elements`, per-node `pinned_inputs` and declared `input_slots`. Unknown keys are rejected. Read by the **Plugin evaluator** and the **VisualAnalyst** for scoring. Owned by comfy-opt; optimus never imports it.

**Task type**:
The discriminator on a **Goal spec** that selects which concrete schema applies. `text_to_image` is the only one.

**Goal axis**:
A user-declared evaluation dimension in the **Goal spec** — name, required description and weight. Vocabulary is open: the user picks the axes that matter for *their* goal. The **VisualAnalyst** is told the axes and their descriptions and emits a score per axis name. The **Plugin evaluator** aggregates the scores into the primary metric using the normalized weights.
_Avoid_: dimension, metric (overloaded), evaluator field.

**Axis weights**:
Relative weights on the **Goal axes**, normalized at load time so they sum to 1. Axis names must be unique.

**Results manifest**:
The per-run file under the output directory that lists every expected output of an evaluation run with its stable identity, retained file, per-axis scores, **Objective metrics**, **Missing evidence**, check results and status, plus aggregates, metric medians, missing-evidence counts and the **Evaluator identity**. Numbers and statuses are kept apart from free-text evaluator prose. A consumer interface, additive-only after first release.

**Run id**:
The name of one standalone evaluation, 1 to 64 characters of letters, digits, `.`, `_` and `-`. A consumer supplies it in `COMFY_OPT_RUN_ID` or comfy-opt mints it; it is claimed by creating the run directory, and a reused id is refused. Not optimus's run id, which optimus generates for `clo optimize` and which is one part of an **Execution identity**.

**Output root**:
The directory comfy-opt writes run directories under: `platform_config.output_root`, defaulting to the target's gitignored `output/`. A standalone run lives in `<output root>/evaluations/<run id>/`. Distinct from optimus's `ExecutionConfig.output_dir`, the fresh leaf optimus assigns to each optimization attempt; that leaf is itself the attempt's run directory and the output root does not apply to it.

**Execution identity**:
The optimus run, experiment and attempt ids recorded, as optimus assigned them, in the status file and manifest of an optimization attempt. Standalone runs record none. Never derived from a directory name. A manifest's `run_id` is the optimus run id when an execution identity is present.

**Re-score**:
A standalone run made by `comfy-opt rescore` that copies a **Source run**'s verified decoded outputs and scores them again under the target's current **Goal spec**, with no ComfyUI call. It has its own **Run id** and run directory, and its manifest carries `source_run`. Distinct from a **Seed replica**, which renders again from the same configuration, and from a rerun of `clo evaluate`, which renders.
_Avoid_: re-run, replay, re-evaluate (for this command).

**Source run**:
The finished run directory a **Re-score** reads: its manifest and retained decoded images, each verified against its recorded digest and decoded before use. Never modified. When a source is itself a re-score, an output's identity still names the run that rendered it, and `source_run` names only the immediate source.

**Status file**:
`status.json` in a run directory: the run's state (`running`, `complete` or `failed`), replaced atomically as the run moves on. A consumer that restarts reads it and does not relaunch a run that is not `running`. A consumer interface, additive-only after first release.

**Workflow inputs**:
`workflow-inputs.yaml` in the **Experiment target**: the `input_slots` and `pinned_inputs` a workflow declares, committed with it independently of any assessment, so it needs no **Goal spec** to be inspected, prepared or rendered. Each kind of declaration has one source, this file or the **Goal spec**. A proposal never changes it.

**Reference binding**:
The mapping, in a bindings file in the **Experiment target**, from a named input slot declared in the **Workflow inputs** or the **Goal spec** to a reference image and its operator-supplied purpose. Written by the consumer before a run; the manifest records which reference fed which slot.

**Experiment target**:
A git-managed directory containing one optimization experiment: `goal.yaml` (optional for a workflow that is only prepared and rendered), `workflow-inputs.yaml` (optional), `bindings.yaml`, `source.json`, `template.json`, `surfaces/`, `input/`, `output/` (gitignored), the setup brief `AGENTS.md`, plus optimus's `clo/manifest.json` + `clo/policy.yaml`. The target carries no scripts; the **Plugin runner** and **Plugin evaluator** are adapter modules. Distinct from comfy-opt itself, which is the goal-agnostic adapter.

**Import finding**:
A problem the import-time checks report about an **Experiment target**'s files: a severity, a code-owned rule, a message and the file, node or key it concerns. Never rolls back or fails the import.

**PlatformAdapter**:
The optimus Protocol that bundles platform-specific components: declared Pydantic schemas for `platform_config` and `platform_policy`, and the runtime methods `scaffold_check()`, `run() → RunnerOutput`, `has_comparable_output(RunnerOutput) → bool` and `evaluate(RunnerOutput, …) → EvaluationResult`. Concrete adapters subclass [[BasePlatformAdapter]] — `ComfyOptPlatformAdapter` is one such; [[CLISubprocessAdapter]] (optimus's built-in concrete) is another.

**BasePlatformAdapter**:
Optimus's base class for the [[PlatformAdapter]] Protocol, importable from `clo.adapters`. It supplies no-op defaults for the advisory hooks, and the four execution methods are abstract, so a forgotten override fails at class-definition time. comfy-opt overrides only the execution methods and the failure-evidence description.

**CLISubprocessAdapter**:
Optimus's built-in concrete `PlatformAdapter` for the two-script plugin contract. Comfy-opt does **not** use this — comfy-opt is a *separate* concrete adapter with its own plugin layout (`template.json` + `surfaces/` + `goal.yaml` + `clo/`) and its own scaffolder (`comfy-opt import`). The two adapters coexist via the registry, distinguished by `manifest.platform`.

**Plugin runner / Plugin evaluator**:
The two stages comfy-opt's adapter runs for every execution, as adapter modules (`comfy_opt.runner`, `comfy_opt.evaluator`), not scripts in the target. The runner submits to **Live ComfyUI** and collects artifacts, emitting a `RunnerOutput` (raw artifacts + exit info); the evaluator reads the runner output and emits an `EvaluationResult` (native metrics, constraints, an evidence reference and details). See **Evaluator pipeline** for the scoring stages.
_Avoid_: "evaluator" alone — always say "plugin evaluator".

**`has_comparable_output`**:
The adapter-defined boolean function optimus consults to decide whether a run can be scored. For comfy-opt: `True` iff no iteration-level fault was recorded and at least one replica decoded cleanly. Partial-replica iterations (e.g. 3 of 4 decoded) still return `True`. `False` only for *iteration-level* faults. `docs/model.md` owns the fault list.

**Setup brief**:
The `AGENTS.md` file `comfy-opt import` writes at the experiment target root: instructions for an agent or a careful user to inspect the template and surfaces, author the goal, set freezes and write the bindings file. comfy-opt does no auto-detection — setup is agent-assisted by design.

**Output check**:
A required element's present verdict or a forbidden element's absent verdict on an output, named `required.<element>` or `forbidden.<element>`, and its aggregate over a batch (`passed`, `failed` or `unverified`, with counts). Derived from the visual analyst's categorical detection, it is evidence for the operator, not a gate: it changes no score, comparability or run state (ADR-0019). The adapter reports each check's aggregate to optimus as a constraint, and optimus alone decides what a constraint excludes.
_Avoid_: using bare "check" for it (optimus's **Check** stage inspects a proposed edit); gate, threshold.

**Scaffold check**:
The plugin-shape check that confirms a plugin can run at all: live ComfyUI reachable, `template.json` and the surface files coherent, freeze and pin references real node/key pairs, declared model files existing. A declared model file is a string value the template gives to a model-file input name (a checkpoint, LoRA, VAE or similar loader input), and it exists when ComfyUI lists it under any model type. Reachability is probed first: with ComfyUI unreachable the check returns the one unreachable error and checks nothing else. Only error findings are scaffold errors. It never writes to the target. comfy-opt also runs the same checks at `comfy-opt import` time (scaffold-then-warn — the `clo/` directory is written even on failure so the user can fix piecewise). Adapter hook: `scaffold_check(plugin_dir, manifest, env)`. It also reports a configured analyst whose key variable no recipient declares, reading names only.

**ComfyUI graph-shape check**:
The MCP server's structural check of an assembled API workflow against live ComfyUI's node catalog. Not ours; the facade owns the tool and action name. It reports in prose and does not check numeric ranges or value types, which ComfyUI's own submission check does. In comfy-opt prose, always called "the ComfyUI graph-shape check" — never "validation" alone.

**Tunable / Frozen**:
Per-parameter optimization status. Default tunable. Precedence: pinned (in the **Workflow inputs** or the **Goal spec**) > `policy.yaml.platform_policy.tuning` frozen list > tunable. A pin is applied at assembly; a freeze is recorded and checked for existence at import, and nothing enforces it at edit time yet.

**Evaluator pipeline**:
The stages that turn retained outputs into evidence for an **Iteration**. The runner collects the outputs. The evaluator measures decoded images, groups identical images for analyst calls, computes output checks and aggregates the scores. The adapter maps that evidence into the evaluation result. **Re-score** uses the same evaluator on existing outputs.

**Objective metrics**:
The five deterministic image measures the **Plugin evaluator** takes from each decoded output with Pillow: `sharpness`, `luminance_mean`, `luminance_std`, `clipped_dark`, `clipped_bright`, versioned together as `metrics-1`. Evidence beside the axis scores: never part of the blend, the aggregate metrics optimus reads, comparability or run state.
_Avoid_: "metric" alone for these — the primary metric and the aggregate metrics optimus reads are different things.

**Evaluator identity**:
The manifest's `evaluator` record `{version, kind, components}`: the pipeline version (`pipeline-1`), the kind and the components that produced the scores (analyst implementation, its model and prompt version, metrics version). Identifiers only: never a base URL, a key or free text.

**Missing evidence**:
A per-output list of `{kind, target}` records naming evidence an output lacks. Kinds are closed: `replica_failed`, `analyst_not_configured`, `analyst_unavailable`, `analyst_malformed`, `not_judged`; `target` names the goal axis or element, or is null for the whole output. The manifest counts entries by kind. An unset analyst key is reported as `analyst_not_configured`; `analyst_key_missing` is a run-level reason, not a kind.

**VisualAnalyst**:
The pluggable stage inside the plugin evaluator that judges an image against the **Goal spec**, behind the `MediaCritic` protocol. Contract: in = one image + the analyst's view of the goal (axes and elements with their descriptions); out = a critique with an **Axis finding** per declared axis, an **Element detection** per goal element, issues, positive traits and an **Improvement pressure**. Shipped implementation `ChatVisionAnalyst` (`chat-vision`): one OpenAI-compatible chat call per dedupe group with the image inline and a JSON-schema response format, on `platform_config.analyst`. Its instructions are `comfy_opt/skills/system/visual-analyst.md`. It is a stage of the plugin evaluator, not an optimus role.

**Output-space constraint**:
The discipline that the analyst's prose (rationales, issues, positive traits, improvement pressure) describes observable media only — never workflow language (nodes, samplers, CFG, LoRAs, schedulers, parameter values). Established by the analyst's prompt, not enforced by the schema. The structural expression of "plugin evaluator describes problems and pressures; the experimenter prescribes fixes."

**Axis finding**:
The analyst's per-axis verdict: `score` (0–1, higher is better per the **Goal axis** description) and `rationale` (short observable-media prose).

**Element detection**:
The analyst's per-element record, keyed by the goal element's name: `detection` (`present`, `absent` or `not_judged`) and a short observable-media `note`. The same shape covers required, optional and forbidden elements: bucket membership lives in the **Goal spec**, not in the detection.

**Improvement pressure**:
A forward-looking hint from the analyst — observable-media language describing what *direction* would help (e.g. "more visible brushwork would lift the painting feel"). Distinct from `issues` (diagnostic) and from the experimenter's edits (prescriptive). Subject to the **Output-space constraint**.

**Surface compliance**:
Optimus's non-suppressible `check_surface_compliance` rejects any changed file not declared as a `SurfaceEntry` in `manifest.surface`. comfy-opt's `import` therefore declares **both** `surfaces/` (a `directory: true` entry) and `template.json` (a file entry), since the experimenter edits both. The floor is file-level only: it permits *any* change to a declared file and cannot express key-level freezes.

**Mechanical decomposition**:
The link-vs-value rule: any node input shaped `[node_id, slot_index]` is a structural connection and never surfaced; everything else is a value and is extracted. Aggressive by default. Relevance is a user policy decision (frozen list), not a decomposition decision. Runs at import.

**EvaluationResult**:
The optimus-defined return value of `adapter.evaluate(runner_output, …)`. Fields include `aggregate_metrics: dict[str, float]` (the primary metric named in `policy.objective.primary_metric` among them), `judgment` (`unjudged` for media with no score), `constraints`, `evidence_ref`, `evaluator_version` and `details: dict[str, object]`, which optimus forwards to neither the conversation nor Git. The comparable/non-comparable signal lives in `has_comparable_output`, not on this object.

**RunnerOutput**:
The optimus-defined return value of `adapter.run(…)`. Holds raw artifacts without interpretation. Its `artifacts: dict[str, str]` bag carries each structured value JSON-encoded under a stable key.

**Seed strategy**:
The runner's record of how seeds were chosen for the iteration's batch — `{label, source}` where `label` is `goal_pinned`, `clamped_for_isolation`, `random` or `no_seed_inputs` and `source` is the precedence step that decided it (`goal_pin`, `surface`, `random`, `none`). Lets a reader distinguish observed variance from seed variation vs. analyst nondeterminism.

**Dedupe group**:
The runner's per-replica grouping by output `sha256`. Replicas with byte-identical artifacts share a `dedupe_group` integer, numbered from 0 in order of first appearance; the **Plugin evaluator** scores each unique group once and propagates the score to all members of the group.

**UI workflow**:
LiteGraph JSON saved by ComfyUI's web UI. Contains visual layout. Stored as `source.json`, never edited.
_Avoid_: graph, workflow file (ambiguous).

**API workflow**:
Flat node-id-keyed JSON accepted by ComfyUI's `/prompt` endpoint. Stored as `template.json`. **Mutable by the experimenter** — both for value changes (typically expressed as surface overrides) and for structural changes (added/removed/rewired nodes, which land in `template.json` directly with surface yaml kept in sync).

**Export**:
Construction of a fresh **UI workflow** from the winning iteration's API state, for opening in ComfyUI's web interface. Intended behavior; no command provides it yet. `source.json` is a *reference for the user*, not a layout target.

**Surface file**:
A yaml file under `surfaces/` containing per-node-id parameter overrides. Produced by **Mechanical decomposition** at import time; edited by the experimenter during iterations.

**Assembler**:
Deep-merge of surface overrides into the API workflow template, then the goal's pinned inputs, producing a runnable workflow. Runs inside the runner before submission; ComfyUI receives a fully-realized workflow.

**Live ComfyUI**:
A running ComfyUI instance reachable over HTTP. Required for the entire comfy-opt system — used for execution, node-catalog queries, and the graph-shape check. comfy-opt does not duplicate any capability that ComfyUI already exposes.

**MCP server (artokun)**:
The npm-distributed `comfyui-mcp` package (MIT, by artokun), pinned to an exact version by ADR-0008 and launched with `npx`. comfy-opt's adapter calls it through the facade for workflow submission, the graph-shape check, node-catalog and model listing, job state, history, output retrieval and logs. Upstream facts live in `docs/primer-comfyui-mcp.md`.

## Relationships

- An **Optimus chain** contains many **Iterations**, each ending in a commit.
- Each attempt of an **Iteration** evaluates one **Surface configuration** via one **Batch** of **Seed replicas**.
- The **Plugin runner** submits the **Surface configuration** to **Live ComfyUI** and emits a **RunnerOutput**.
- Optimus consults `has_comparable_output(RunnerOutput)` to score the run with the **Plugin evaluator** or to treat it as a failed run.
- The **Goal spec** lives in the **Experiment target**, not in comfy-opt.

## Example dialogue

> **Dev:** "When the runner produces a **Batch**, are those distinct candidates we pick the best from?"
> **Domain expert:** "No — a **Batch** is N **Seed replicas** of one **Surface configuration**. We batch to avoid over-correcting on a single random trial, not to do selection. Selection between configurations is what optimus iterations are for."

> **Dev:** "If the workflow rejects, what signals that downstream?"
> **Domain expert:** "Optimus asks the adapter `has_comparable_output(runner_output)`. A rejection makes that `False`. Standalone, `clo evaluate` fails the command; in an optimization, optimus repairs the attempt from `describe_runner_output`, or aborts the run when it is the baseline."

## Closed questions

- **Workflow-running strategy**: assemble-and-submit. The runner deep-merges `surfaces/*.yaml` over `template.json` and submits the resulting API dict to ComfyUI via the MCP server. Saved-workflow + parameter-overrides was rejected (poor fit with the no-patch / files-as-truth model).
- **Structural mutations scope**: core, not deferred. The experimenter may edit `template.json` (add/remove nodes, rewire connections) when surface edits are insufficient; decomposition is an *onramp*, not a constraint.
- **Patch artifact**: there is no separate `Patch` object. The experimenter edits the worktree directly.

## Disambiguation rules

- "candidate" — do not use. A **Surface configuration** is what the experimenter produces; a **Seed replica** is what ComfyUI executes.
- "generation" / "population" / "evolutionary" — do not use. Optimus is a single linear chain, not a population-based search. Cross-chain exploration, if any, is done by an external system running multiple optimus chains and is outside comfy-opt.
- "evaluator" — always disambiguate. The adapter's evaluator stage (`comfy_opt.evaluator`) is the **Plugin evaluator**; optimus has no evaluator role in the SDK loop.
- "passed" — do not use for comparability. The comparable/non-comparable signal lives in `has_comparable_output`. A check or constraint status `passed` is a different, defined term.
- "analyst" — do not use as a role name. The **VisualAnalyst** is the model-backed image critic inside the plugin evaluator, configured by `platform_config.analyst`; it is not an optimizer.
- **Bare "validate" / "validation" is banned in prose unless qualified.** Three distinct things share the word: (1) **Scaffold check** (plugin-shape, `adapter.scaffold_check`); (2) manifest/policy schema parse (Pydantic `model_validate` at load — never just "validate"); (3) **ComfyUI graph-shape check** (the MCP server's structural check).
