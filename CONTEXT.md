# comfy-opt

ComfyUI-specific [[PlatformAdapter]] for the optimus closed-loop optimizer. Drives a single linear experiment chain that mutates a ComfyUI workflow toward a structured goal.

## Language

**Optimus chain**:
A single linear sequence of experiments on one git branch, driven by `optimus`. Each link is one committed iteration with one **Outcome**.
_Avoid_: run, generation, population.

**Iteration**:
One step in an optimus chain: planner → proposer → validator → runner → router → success_evaluator | failure_evaluator → commit → memory_summarizer. Produces exactly one **Surface configuration** and exactly one **Outcome**.
_Avoid_: generation, trial.

**Outcome**:
The optimus-owned `Literal["success", "revise", "abandoned"]` discriminator on a committed iteration. Replaces the older `passed: bool`. `derive_best_experiment` selects parents from `success` only; `revise` is a real negative result; `abandoned` is a marker commit produced when the validator or repair loop burned out. The `CLO-Outcome` git trailer carries this on every commit.
_Avoid_: passed, status (overloaded), result.

**Surface configuration**:
The full set of values across `surfaces/*.yaml` at one point in the chain. The thing the patch proposer mutates and the runner submits to ComfyUI.
_Avoid_: candidate, individual, genome.

**Seed replica**:
One ComfyUI execution of a **Surface configuration** with one seed value. The runner produces N replicas per iteration to avoid over-correcting on a single random trial — replicas are not distinct candidates.
_Avoid_: candidate, sample.

**Batch**:
The set of **Seed replicas** evaluated within one **Iteration**. Always shares one **Surface configuration**; varies only seeds (subject to seed discipline).
_Avoid_: generation, population.

**Goal spec**:
`goal.yaml` in the experiment target directory. Structured description of desired output (required/optional/forbidden elements, style targets, video targets, priority weights). Read by the plugin evaluator for scoring and by the agent evaluators / planner as context. Schema is a Pydantic discriminated union on `task_type`, owned by comfy-opt; optimus never imports it.

**Task type**:
The discriminator on a **Goal spec** that selects which concrete schema applies (e.g. `text_to_video` → `VideoGoal`, `text_to_image` → `ImageGoal`). Determines which metrics, segments, and mutation strategies are relevant for an iteration.

**Priority weights**:
Per-axis relative weights in the **Goal spec**. Normalized at load time — users supply ratios, the loader makes them sum to 1. Define how the **Plugin evaluator** combines per-axis scores into the primary metric.

**Experiment target**:
A git-managed directory containing one optimization experiment: `goal.yaml`, `source.json`, `template.json`, `surfaces/`, `input/`, `output/`, plus optimus's `clo/manifest.json` + `clo/policy.yaml` + `clo/runner.py` + `clo/evaluator.py`. Distinct from comfy-opt itself, which is the goal-agnostic adapter.

**PlatformAdapter**:
Optimus protocol that bundles platform-specific components: prompt addenda + context providers for the six LLM-driven roles (`patch_proposer`, `validator`, `success_evaluator`, `failure_evaluator`, `experiment_planner`, `memory_summarizer`); declared Pydantic schemas for `platform_config` and `platform_policy`; runtime methods `validate()`, `run() → RunnerOutput`, `has_comparable_output(RunnerOutput) → bool`, `evaluate(RunnerOutput, …) → EvaluationResult`. comfy-opt is one implementation; `GenericPlatformAdapter` is the default.

**Plugin runner / Plugin evaluator**:
The two scripts a plugin ships under `clo/`. `runner.py` executes the plugin and emits a `RunnerOutput` (raw artifacts + exit info). `evaluator.py` reads the runner output and emits an `EvaluationResult` (metric + structured insight). For comfy-opt, the runner submits to **Live ComfyUI** and collects artifacts; the evaluator runs the rest of the **Evaluator pipeline** (objective metrics → VisualAnalyst → cross-segment → aggregation → PII scrubber).
_Avoid_: "evaluator" alone — always disambiguate "plugin evaluator" vs "agent evaluator" in prose.

**Agent evaluator**:
Either of the two LLM-driven workflow roles invoked after the **Plugin evaluator**: **Success evaluator** when `has_comparable_output` returned true; **Failure evaluator** otherwise. Distinct from the plugin evaluator.

**Success evaluator**:
The LLM agent role invoked when `adapter.has_comparable_output(runner_output)` returned `True`. Reads the plugin evaluator's `EvaluationResult` (per-axis scores, segments, detected elements) and prior history. Produces a structured commit envelope describing axis-level strengths, weaknesses, and preservation candidates. Goal-schema-aware.

**Failure evaluator**:
The LLM agent role invoked when `adapter.has_comparable_output(runner_output)` returned `False`. Reads ComfyUI rejection messages, runtime logs, missing-output evidence, and any partial artifacts. Produces structured analysis with a routing decision (`repair_target`): either `"repair"` (the proposer mis-implemented; loop back without committing) or `"revise"` (the hypothesis itself is the problem; commit `CLO-Outcome: revise` and let next iteration's planner revise). ComfyUI-domain-aware. The single judge of failure-path responsibility.

**Repair loop**:
The bounded in-iteration retry triggered by `repair_target: "repair"`. Cap: 3 attempts (optimus's `policy.stop_conditions.repair_attempts_cap`). On burnout the iteration is **abandoned** with reason `"repair-burnout"`; a marker commit is written. The proposer reuses its normal agent with a `RepairContextProvider` injecting the original plan, the failure evaluator's repair direction, and prior failed repair attempts.

**Repair target**:
The failure evaluator's routing decision: `"repair"` → loop back to proposer with the original plan + repair direction, no `success`/`revise` commit; `"revise"` → commit with `CLO-Outcome: revise` and let the planner revise next iteration. Replaces any mechanical "did ComfyUI accept the graph" seam — the judgment is interpretive and reads the full evidence.

**Result router**:
A deterministic optimus executor that calls `adapter.has_comparable_output(runner_output)`. `True` → plugin evaluator → success evaluator → commit (`success`). `False` → failure evaluator, whose `repair_target` then dictates either back-to-proposer (no commit) or commit (`revise`).

**`has_comparable_output`**:
The adapter-defined boolean function the **Result router** consults. For comfy-opt: `True` iff ComfyUI accepted the workflow, queue ran to completion, and all expected output artifacts exist and decode cleanly. `False` for any of: unreachable ComfyUI, graph-rejection, runtime error, missing/undecodable output, or evaluator-pipeline error. Replaces the older `passed: bool` field on `EvaluationResult`.

**Validator**:
A workflow executor (new in optimus) that runs between the proposer and runner. Two layers: mechanical pre-check (parse + surface path compliance, today's `patch_validator` skill) followed by an adversarial LLM agent that hunts for rule violations only — frozen keys touched, broken connections, illegal parameter values, structural-mutation policy breaches. Not concerned with strategic value of the patch; that is the planner/evaluator's job. Adapters contribute a prompt addendum + context provider, not a constructed agent. Adversary returns severity-tagged objections; only `high` blocks. Burnout → `Abandoned("validator-burnout")`.

**Tunable / Frozen**:
Per-parameter optimization status. Default tunable. Precedence: **Goal spec** pinned > `policy.yaml.platform_policy.tuning` frozen list > tunable. Enforced by the **Validator** via comfy-opt's prompt addendum.

**Evaluator pipeline**:
The ordered sequence of stages comfy-opt runs to score one **Iteration**. Split across the runner/evaluator boundary: **`runner.py`** executes ComfyUI submission, completion polling, and artifact collection; **`evaluator.py`** runs frame sampling → objective metrics → VisualAnalyst → cross-segment analysis → aggregation → PII scrubber → `EvaluationResult` assembly. Stage configuration from `manifest.platform_config.evaluator`.

**VisualAnalyst**:
The pluggable stage inside `evaluator.py` that scores media against the **Goal spec**. Contract: in = sampled frames + goal + segment metadata; out = `MediaAnalysisResult` — a per-task discriminated schema (`ImageAnalysisResult` | `VideoAnalysisResult`) with a closed axis set per task, structured `issues` / `positive_traits` / `detected_elements`, and per-segment scores for video. MVP implementation `ContactSheetVLMAnalyst` (frames → contact sheet → vision-model call); future implementation `ViTAnalyst` (direct video → ViT).

**Output-space constraint**:
The schema rule that `improvement_pressure` strings (and similar VLM prose fields) describe observable media problems only — never workflow language (nodes, samplers, CFG, LoRAs, schedulers, parameter values). Enforced by a regex blocklist at schema validation time. The structural expression of "plugin evaluator describes problems; planner prescribes fixes."

**PII scrubber**:
Final pre-assembly stage inside `evaluator.py`. Trust boundary between local-only raw evaluation data and remote-callable prose that flows to optimus's planner/proposer/agent-evaluators (which call out to hosted model APIs that may log inputs). Sanitizes free-text fields in `details.*`; numeric metrics pass through unchanged.

**Mechanical decomposition**:
The link-vs-value rule: any node input shaped `[node_id, slot_index]` is a structural connection and never surfaced; everything else is a value and is extracted. Aggressive by default — every reasonable parameter becomes a yaml key. Relevance is a user policy decision (frozen list), not a decomposition decision.

**Memory summarizer**:
The LLM-driven optimus role (now a first-class agent in the revised optimus, not deterministic) that runs after every commit on all three outcomes. Three role-specific context providers (success / revise / abandoned) feed the same agent. Success → `lessons.md`. Revise & abandoned → `failed_directions.md` (abandons tagged `[abandoned: <reason>]`). comfy-opt contributes a prompt addendum focused on ComfyUI failure patterns, axis-level evidence, and surface-yaml editing lessons.

**EvaluationResult**:
The optimus-defined return value of `adapter.evaluate(runner_output, …)`. Fields: `aggregate_metrics: dict[str, float]` (includes the primary metric named in `policy.objective.primary_metric`) and `details: dict[str, object]`. The older `passed`, `failure_summary`, and `failure_modes` fields are removed in the revised optimus; the comparable/non-comparable signal lives in `has_comparable_output`, not on this object.

**RunnerOutput**:
The optimus-defined return value of `adapter.run(…)`. Holds raw artifacts (output file paths, stdout/stderr, exit info, ComfyUI response payloads) without interpretation. Consumed by `has_comparable_output` (to route) and by the **Plugin evaluator** (to score, when routed to success).

**UI workflow**:
LiteGraph JSON saved by ComfyUI's web UI. Contains visual layout. Stored as `source.json`, never edited.
_Avoid_: graph, workflow file (ambiguous).

**API workflow**:
Flat node-id-keyed JSON accepted by ComfyUI's `/prompt` endpoint. Stored as `template.json`. **Mutable by the patch proposer** — both for value changes (typically expressed as surface overrides) and for structural changes (added/removed/rewired nodes, which land in `template.json` directly with surface yaml kept in sync).

**Export**:
Construction of a fresh **UI workflow** from the winning iteration's API state, for opening in ComfyUI's web interface. Layout is built per export — `source.json` is a *reference for the user*, not a layout target. Surviving node IDs may have their original positions preserved; new nodes get auto-placed.

**Surface file**:
A yaml file under `surfaces/` containing per-node-id parameter overrides. Produced by **Mechanical decomposition** at import time; edited by the **Patch proposer** during iterations.

**Assembler**:
Trivial deep-merge of surface overrides into the API workflow template, producing a runnable workflow. Runs inside `runner.py` before submission; ComfyUI receives a fully-realized workflow.

**Live ComfyUI**:
A running ComfyUI instance reachable over HTTP. Required for the entire comfy-opt system — used for execution, node-catalog queries, and validation. comfy-opt does not duplicate any capability that ComfyUI already exposes.

**MCP server (artokun)**:
The npm-distributed `comfyui-mcp@0.8.0` package (MIT, by artokun), launched via `npx comfyui-mcp`. comfy-opt's adapter calls it for workflow submission, structural validation, node-catalog and model listing, queue/job status. A read-only tool subset is exposed to the LLM agent roles via per-role MCP-client allowlists; workflow-mutation MCP tools are never exposed to agents (the proposer edits files directly under the no-patch model).

## Relationships

- An **Optimus chain** contains many **Iterations**, each terminating in a commit with an **Outcome**.
- An **Iteration** evaluates one **Surface configuration** via one **Batch** of **Seed replicas**.
- The **Plugin runner** submits the **Surface configuration** to **Live ComfyUI** and emits a **RunnerOutput**.
- The **Result router** consults `has_comparable_output(RunnerOutput)` to dispatch the **Plugin evaluator** + **Success evaluator**, or the **Failure evaluator**.
- The **Goal spec** lives in the **Experiment target**, not in comfy-opt.

## Example dialogue

> **Dev:** "When the runner produces a **Batch**, are those distinct candidates we pick the best from?"
> **Domain expert:** "No — a **Batch** is N **Seed replicas** of one **Surface configuration**. We batch to avoid over-correcting on a single random trial, not to do selection. Selection between configurations is what optimus iterations are for."

> **Dev:** "So if the workflow rejects, we set `passed: false`?"
> **Domain expert:** "Not anymore. There's no `passed`. The **Result router** asks the adapter `has_comparable_output(runner_output)`. A rejection makes that `False`, which sends the iteration to the **Failure evaluator**. The failure evaluator then decides whether this is a `repair` (back to proposer, no commit yet) or a `revise` (commit with `CLO-Outcome: revise`)."

## Closed questions

- **Workflow-running strategy**: assemble-and-submit. The runner deep-merges `surfaces/*.yaml` over `template.json` and submits the resulting API dict to ComfyUI via the MCP server. Saved-workflow + parameter-overrides was rejected (poor fit with the no-patch / files-as-truth model).
- **Structural mutations scope**: core, not deferred. The proposer may edit `template.json` (add/remove nodes, rewire connections) when surface edits are insufficient; decomposition is an *onramp*, not a constraint.
- **Export model**: build a new UI workflow from the winning API state. `source.json` informs layout for surviving node IDs but is not a structural template.
- **MCP server**: artokun `comfyui-mcp@0.8.0` via npm. Skills (domain markdown) vendored and re-curated from the same upstream rather than referenced via GitHub clone — single-source install.
- **Patch artifact**: removed (per `optimus/docs/no-patch.PRD.md`). The proposer edits the worktree directly; the validator inspects `git diff <parent>..HEAD`. There is no separate `Patch` object.

## Flagged ambiguities

- "candidate" was used in early framing to mean both **Surface configuration** and **Seed replica** — resolved: in comfy-opt language, a configuration is what the proposer produces and a replica is what ComfyUI executes.
- "generation" / "population" / "evolutionary" were used in early framing — resolved: optimus is a single linear chain, not a population-based search. Cross-chain exploration is the orchestrating-agent layer above optimus and is out of scope for comfy-opt MVP.
- "evaluator" is used at two levels: the plugin's `evaluator.py` script (**Plugin evaluator**) and the agent roles **Success evaluator** / **Failure evaluator**. Always disambiguate in prose.
- "passed" was used during early grilling to mean "produced a comparable result." The revised optimus removed `EvaluationResult.passed` entirely; that signal now lives in `has_comparable_output`. Prefer that term.
- "analyst" was the role name during grilling; the revised optimus uses **evaluator** for these roles. Prefer that term.
