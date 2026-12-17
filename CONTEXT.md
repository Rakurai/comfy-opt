# comfy-opt

An optimus [[PlatformAdapter]] for ComfyUI workflows. Optimus owns the optimization loop; comfy-opt owns the ComfyUI-specific behavior behind the adapter seams: UI↔API translation, mechanical decomposition into surfaces, the plugin runner and plugin evaluator, prompt content, trust partitioning, and ComfyUI-specific proposer checks. Its `core/` code is kept free of optimus imports for testability, not as a separate product surface.

## Language

**Optimus chain**:
A single linear sequence of experiments on one git branch, driven by `optimus`. Each link is one committed iteration with one **Outcome**.
_Avoid_: run, generation, population.

**Iteration**:
One step in an optimus chain: planner (reads `prior_terminal` + chain history) → proposer (with proposer-check feedback loop) → runner → router → success_evaluator | failure_evaluator → commit. Produces exactly one **Surface configuration** and exactly one **Outcome**.
_Avoid_: generation, trial.

**Outcome**:
The optimus-owned `Literal["success", "revise", "abandoned"]` discriminator on a committed iteration. `derive_best_experiment` selects parents from `success` only; `revise` is a real negative result; `abandoned` is a marker commit produced on any **Burnout** (proposer-check, repair, or any role/transform malformed-output cap). The `CLO-Outcome` git trailer carries this on every commit.
_Avoid_: status (overloaded), result.

**Surface configuration**:
The full set of values across `surfaces/*.yaml` at one point in the chain. The thing the patch proposer mutates and the runner submits to ComfyUI.
_Avoid_: candidate, individual, genome.

**Seed replica**:
One ComfyUI execution of a **Surface configuration** with one seed-input tuple. The runner produces N replicas per iteration (config: `seed_replicas`, default 4) to avoid over-correcting on a single random trial — replicas are not distinct candidates. Per-replica seed values are recorded in `RunnerOutput.artifacts["replicas"][i].seeds` keyed `<node_id>.<input_name>`.

**Seed input**:
An INT-typed workflow input whose key name matches `seed | noise_seed | rand_seed` (case-insensitive) or whose catalog entry marks it `control_after_generate`. Detected by the runner; the union of detected seed inputs is the iteration's vary-domain. Each is resolved independently through the seed precedence chain (goal pin > surface override > runner draw).

**Chain seed**:
The deterministic seed-of-seeds for an Optimus chain. Default: `int(sha256(<first-commit-hash>)[:16], 16)`. Per-input draws are deterministic from the chain seed, the run identity, the replica index and the input, so re-running a chain reproduces the same seed sequence. Override via `manifest.platform_config.chain_seed`.

**Batch**:
The set of **Seed replicas** evaluated within one **Iteration**. Always shares one **Surface configuration**; varies only seeds (subject to seed discipline).
_Avoid_: generation, population.

**Goal spec**:
`goal.yaml` in the experiment target directory. Structured description of desired output: free-form `prompt` / `negative_prompt`, `required_elements` / `optional_elements` / `forbidden_elements` lists, `style_targets`, `video_targets` (video only), an ordered `axes` list of user-declared **Goal axes**, per-node `pinned_inputs`, and free-form `notes`. Read by the **Plugin evaluator** for scoring and by the **Agent evaluators** / planner as context. Schema is a Pydantic discriminated union on `task_type`; unknown top-level keys are preserved as **non-trusted** `extra_context` and reach agents as raw context (`extra="forbid"` on nested blocks). The loader partitions fields into non-trusted `Goal` and trusted `TrustedGoal` (see **Trusted**); sensitive prose belongs in `goal.trusted.yaml`, not loose top-level keys, and trusted sidecar content supersedes top-level goal assumptions. Owned by comfy-opt; optimus never imports it.

**Task type**:
The discriminator on a **Goal spec** that selects which concrete schema applies (e.g. `text_to_video` → `VideoGoal`, `text_to_image` → `ImageGoal`). Determines which metrics, segments, and mutation strategies are relevant for an iteration.

**Goal axis**:
A user-declared evaluation dimension in the **Goal spec** — name + description + weight. Vocabulary is open: the user picks the axes that matter for *their* goal. The **VisualAnalyst** is told the axes and their descriptions and emits a score per axis name. The **Plugin evaluator** aggregates `axis_scores` into the primary metric using the normalized weights on `Goal.axes`. comfy-opt ships *suggested* axis sets per task type as scaffolding at import time; users edit freely.
_Avoid_: dimension, metric (overloaded), evaluator field.

**Axis weights**:
Relative weights on the **Goal axes** declared in the same `goal.yaml`. Normalized at load time — users supply ratios, the loader makes them sum to 1. Axis names must be unique (validated once at chain start).

**Results manifest**:
The per-run file under the output directory that lists every expected output of an evaluation run with its stable identity, retained file, per-axis scores, **Objective metrics**, **Missing evidence**, check results and status, plus aggregates, metric medians, missing-evidence counts and the **Evaluator identity**. Numbers and statuses are kept apart from free-text evaluator prose. A consumer interface, additive-only after first release.

**Run id**:
The name of one standalone evaluation, 1 to 64 characters of letters, digits, `.`, `_` and `-`. A consumer supplies it in `COMFY_OPT_RUN_ID` or comfy-opt mints it; it is claimed by creating the run directory, and a reused id is refused. Not optimus's chain run id, which optimus generates for `clo optimize`.

**Output root**:
The directory comfy-opt writes run directories under: `platform_config.output_root`, defaulting to the target's gitignored `output/`. A standalone run lives in `<output root>/evaluations/<run id>/`. Distinct from optimus's `ExecutionConfig.output_dir`, which optimus chooses for an optimization iteration; that directory is itself the iteration's run directory and the output root does not apply to it.

**Re-score**:
A standalone run made by `comfy-opt rescore` that copies a **Source run**'s verified decoded outputs and scores them again under the target's current **Goal spec**, with no ComfyUI call. It has its own **Run id** and run directory, and its manifest carries `source_run`. Distinct from a **Seed replica**, which renders again from the same configuration, and from a rerun of `clo evaluate`, which renders.
_Avoid_: re-run, replay, re-evaluate (for this command).

**Source run**:
The finished run directory a **Re-score** reads: its manifest and retained decoded images, none of which is trusted until each output's path, hash, decode and identity check out. Never modified. When a source is itself a re-score, an output's identity still names the run that rendered it, and `source_run` names only the immediate source.

**Status file**:
`status.json` in a run directory: the run's state (`running`, `complete` or `failed`), replaced atomically as the run moves on. A consumer that restarts reads it and does not relaunch a run that is not `running`. A consumer interface, additive-only after first release.

**Reference binding**:
The mapping, in a bindings file in the **Experiment target**, from a named input slot declared in the **Goal spec** to a reference image and its operator-supplied purpose. Written by the consumer before a run; the manifest records which reference fed which slot.

**Experiment target**:
A git-managed directory containing one optimization experiment: `goal.yaml`, an optional gitignored `goal.trusted.yaml` sidecar, `bindings.yaml`, `source.json`, `template.json`, `surfaces/`, `input/`, `output/` (gitignored), the setup brief `AGENTS.md`, plus optimus's `clo/manifest.json` + `clo/policy.yaml`. The target carries no scripts; the **Plugin runner** and **Plugin evaluator** are adapter modules. Distinct from comfy-opt itself, which is the goal-agnostic adapter.

**Import finding**:
A problem the import-time checks report about an **Experiment target**'s files: a severity, a code-owned rule, a message and the file, node or key it concerns. Never carries a trusted value, never rolls back or fails the import, and distinct from **ComfyObjection**, which is the proposer precheck's structure.

**PlatformAdapter**:
The optimus Protocol that bundles platform-specific components: prompt addenda + a single `context_provider(role, ctx, msg)` dispatcher for the four LLM-driven primary roles (`patch_proposer`, `success_evaluator`, `failure_evaluator`, `experiment_planner`); declared Pydantic schemas for `platform_config` and `platform_policy`; runtime methods `scaffold_check()`, `run() → RunnerOutput`, `has_comparable_output(RunnerOutput) → bool`, `evaluate(RunnerOutput, …) → EvaluationResult`; the diff-time hooks `proposer_precheck()` and `proposer_check()`; `post_process(role, ctx, output)`; and `role_runner(role)`. Per-role behavior (trust enforcement, audit logging, debug capture) lives inside comfy-opt's custom **RoleRunner** returned by `role_runner(role)`. The **VisualAnalyst** calls its endpoint through comfy-opt's own HTTP client; the proposer critic uses optimus's `typed_call` primitive directly. Concrete adapters subclass [[BasePlatformAdapter]] — `ComfyOptPlatformAdapter` is one such; [[CLISubprocessAdapter]] (optimus's built-in concrete) is another.

**BasePlatformAdapter**:
Optimus's no-op-defaults base class for the [[PlatformAdapter]] Protocol. Lives in `clo.adapters` (importable from there). Provides advisory-hook defaults: `prompt_fragment` returns `""`, `context_provider` returns `None`, `proposer_precheck` returns `[]`, `proposer_check` returns `None`, `post_process` is identity, `role_runner(role)` returns optimus's `DefaultRoleRunner`. The four execution methods (`scaffold_check`, `run`, `has_comparable_output`, `evaluate`) are abstract, so a forgotten override fails at class-definition time. `ComfyOptPlatformAdapter` subclasses it and overrides every advisory hook plus the four execution methods, and returns a comfy-opt-specific `RoleRunner` from `role_runner(role)`.

**CLISubprocessAdapter**:
Optimus's built-in concrete `PlatformAdapter` for the two-script (`clo/runner.py` + `clo/evaluator.py`) plugin contract. The thing `clo scaffold` generates plugins for; the thing `examples/invoice-extractor/` runs against. Comfy-opt does **not** use this — comfy-opt is a *separate* concrete adapter with its own plugin layout (`template.json` + `surfaces/` + `goal.yaml` + `clo/`) and its own scaffolder (`comfy-opt import`). The two adapters coexist via the registry, distinguished by `manifest.platform`.

**Plugin runner / Plugin evaluator**:
The two stages comfy-opt's adapter runs for every iteration, as adapter modules (`comfy_opt.runner`, `comfy_opt.evaluator`), not scripts in the target; other documents write them as `runner.py` and `evaluator.py`. The runner submits to **Live ComfyUI** and collects artifacts, emitting a `RunnerOutput` (raw artifacts + exit info); the evaluator reads the runner output and emits an `EvaluationResult` (metric + structured insight). The evaluator runs the **Evaluator pipeline** (objective metrics → VisualAnalyst → cross-segment → aggregation). The **Output transform** is downstream of both stages — see its own entry. Note: although they share names with [[CLISubprocessAdapter]]'s plugin contract, they are comfy-opt's own — comfy-opt does not use `CLISubprocessAdapter`, and the manifest declares no runner or evaluator script.
_Avoid_: "evaluator" alone — always disambiguate "plugin evaluator" vs "agent evaluator" in prose.

**Agent evaluator**:
Either of the two LLM-driven workflow roles invoked after the **Plugin evaluator**: **Success evaluator** when `has_comparable_output` returned true; **Failure evaluator** otherwise. Distinct from the plugin evaluator.

**Success evaluator**:
The LLM agent role invoked when `adapter.has_comparable_output(runner_output)` returned `True`. Reads the plugin evaluator's `EvaluationResult` (per-axis scores, segments, detected elements) and prior history. **Wire output is optimus's frozen `SuccessAnalysis` = `{lesson, success_summary}`** — two prose strings. The richer interpretation comfy-opt wants (axis-level strengths/weaknesses, preservation candidates, an honest `win_worth_keeping` self-assessment) is **not a wire schema**: it is shaped by prompt addenda into the `lesson`/`success_summary` prose, and anything the planner must re-read later is written to `EvaluationResult.details` / `output_dir`. Goal-schema-aware. Output passes through the **Output transform** before reaching the commit envelope.
_Avoid_: SuccessEnvelope (deleted as a wire type — survives only as prompt taxonomy + logged detail).

**Failure evaluator**:
The LLM agent role invoked when `adapter.has_comparable_output(runner_output)` returned `False`. Reads ComfyUI rejection messages, runtime logs, missing-output evidence, and any partial artifacts. **Wire output is optimus's frozen `FailureAnalysis` = `{diagnosis: str, repair_target, repair_direction, revise_direction}`.** The one control-flow field is `repair_target ∈ {repair, revise}` — `"repair"` (proposer mis-implemented; loop back without committing) or `"revise"` (the hypothesis is the problem; commit `CLO-Outcome: revise`). The **comfy failure-class** taxonomy (`comfy_rejection | comfy_runtime | unreachable | decode_failure | missing_output | mcp_error | evaluator_error | other`, ADR-0012) and any `confidence` are **not wire fields**: they are prompt-side categories that shape the agent's `diagnosis` prose and inform its `repair_target` choice; they are logged to `details`/`output_dir` for audit, never branched on mechanically. ComfyUI-domain-aware. The single judge of failure-path responsibility. Output passes through the **Output transform** before reaching the commit envelope (revise path) or the proposer's repair-context provider (repair path).
_Avoid_: a typed `Diagnosis` enum / `confidence` field on the wire (deleted — prompt taxonomy + logged detail only).

**ProposerCheckObjection**:
**Optimus's wire type** (`clo/models/abandon_envelope.py`), exactly `{severity: Literal["high","medium","low"], message: str}` — no `rule`, `target`, or `evidence_refs`. `proposer_precheck() -> list[ProposerCheckObjection]` returns these; comfy-opt imports the type. **Severity does not gate** — optimus flattens every objection to a feedback string and any non-empty list fails the precheck (see **Proposer precheck**). The rich internal finding comfy-opt builds (`rule`, `target`, `evidence_refs`) is a separate adapter-internal structure (**ComfyObjection**) that down-projects to this `{severity, message}` at the seam.
_Avoid_: treating the rich `rule`/`target`/`evidence_refs` shape as the wire type.

**ComfyObjection**:
comfy-opt's adapter-internal mechanical finding, never crossing the optimus seam. Fields: `severity`, `rule` (closed enum — see **Proposer check rules**), `target` (surface-yaml path or template node-id selector, e.g. `"surfaces/sampler.yaml#3.cfg"`), `message`, `evidence_refs` (diff line numbers, `/object_info` paths). Used to (a) render precise **Feedback** prose and (b) populate the audit/debug record. At `proposer_precheck` return, each maps to an optimus `ProposerCheckObjection(severity, message)` with `message` = rendered prose (rule + target + evidence folded in). `severity` survives as **presentation only** (render high-severity first/loudest); it does not gate — the precheck gate is binary (any objection → re-feed Feedback; none → proceed to critic).

**Role**:
A fortified call-unit: `agent + retry + (optional check)`. Four primary roles in comfy-opt: **Patch proposer**, **Success evaluator**, **Failure evaluator**, **Experiment planner**. Every role has at minimum schema-level retry-with-feedback on its own structured output; only the proposer also has an external **Check** (the **Proposer check**). The **Output transform** is not a role — it is a **Downstream transform**. Memory is planner-internal state (the planner reads `prior_terminal` and chain history at iteration start); it is not a role.
_Avoid_: agent (the term names the LLM call inside; a Role is the wrapped call-unit).

**Check**:
The validation stage of a **Role**. A function `(agent_output) -> feedback | pass`. Mechanism is opaque — Python, regex, single LLM call, panel of LLM calls — the consuming role only sees pass-or-feedback. A check failure shapes into prose **Feedback** that re-feeds the same agent. comfy-opt's only external check is the **Proposer check** on the patch proposer; every other role's check is just its own schema validator. Checks are not roles — they have no separate retry, schema, or burnout policy of their own; the role's loop owns retry.

**Output check**:
A required element's present verdict or a forbidden element's absent verdict on an output, named `required.<element>` or `forbidden.<element>`, and its aggregate over a batch (`passed`, `failed` or `unverified`, with counts). Derived from the visual analyst's categorical detection, it is evidence for the operator and the planner, not a gate: it changes no score, comparability or run state (ADR-0019).
_Avoid_: using bare "check" for it; a role's **Check** (validation stage whose feedback re-feeds the role) and the **Proposer check** are different things; gate, threshold, constraint (the pinned optimus result calls the aggregate a constraint, but it gates nothing in comfy-opt).

**Feedback**:
Output a **Check** produces when the role's last call did not pass. Fed back into the same agent on the next retry. Shape is whatever the agent reads usefully — typically markdown prose, optionally with a structured-objection list inline. Distinct from a quality critique; feedback says "your last output failed to pass; here's why," not "your last output was strategically wrong."

**Proposer check**:
The patch proposer's check. Two layers: a **Proposer precheck** (mechanical pre-check, `adapter.proposer_precheck`) emitting **ProposerCheckObjection**s for the categorical rules (`frozen_key_touched`, `freeze_list_drift`, `node_id_renumbered`, `surface_template_inconsistency`); plus the **Proposer critic** (one advisory LLM call) that reads the diff + mechanical objections + freeze list + the proposer's commit message + `comfy_workflow_inspector` + the **ComfyUI graph-shape check** output, and emits free prose objections. Output of both layers is concatenated into one **Feedback** block re-fed to the proposer. Remit is **legality only** — does the change satisfy user-declared constraints (freeze list, pinned inputs) and ComfyUI's structural requirements (graph parses, models exist, values in-range)? Quality is the proposer's responsibility; alignment with the planner's hypothesis is future work. Not a Role — its retry budget is the patch_proposer Role's loop.

**Downstream transform**:
A function operating on a **Role**'s successful output, post-retry. Optional, identity-when-unconfigured. Distinct from a **Check**: there is no feedback path back to the source role — the transform's output goes downstream to consumers (commit envelope, planner). May have its own bounded retry on **Output-shape failure** (the transform itself is an LLM call) but that retry burns out into chain-level abandon, not into feedback. comfy-opt has one downstream transform: the **Output transform** on the success_evaluator and failure_evaluator outputs.

**Transient failure**:
A service-side or transport-side error preventing an agent or transform call from producing any output — endpoint unreachable, transport timeout, auth misconfigured, OOM at the endpoint. Indicates the *environment* is broken. Bounded retry-with-backoff at the call-site; on burnout the chain **Halts** (no commit, exit non-zero, surface to user). The next iteration would hit the same problem.

**Output-shape failure**:
The agent or transform call produced something, but the something is malformed (Pydantic schema rejected, model_validator rejected) or the **Check** rejected. Indicates the *model* is confused about its task. Retry-with-Feedback within the role's loop; on burnout the iteration is **Abandoned** with a per-role reason.

**Halt**:
Chain-level stop. Triggered by **Transient failure** burnout, by **Output transform** burnout (the scrubber raises `TransientCallError` rather than leak unscrubbed content), or by `planner_malformed` schema burnout (`PLANNER_SPEC.schema_burnout = "halt"`). No commit, exit non-zero, problem surfaced to the user. Distinct from **Burnout** (which abandons one iteration but lets the chain continue). Note: there is no longer a separate "trust violation" halt — trust is structural (see **Trusted**), so the wire-check halt was removed.

**Burnout**:
**Output-shape failure** retry cap hit on a Role. Iteration is abandoned with a marker commit (`CLO-Outcome: abandoned`, `CLO-Abandoned: <reason>`). All abandons count toward `policy.stop_conditions.max_abandoned_iterations`. Reasons are optimus's **closed enum** — `proposer_malformed`, `success_evaluator_malformed`, `failure_evaluator_malformed`, `planner_malformed` (`RoleMalformedReason`), plus `proposer_check_burnout` and `repair_burnout`. comfy-opt adds none — the **Output transform** is *not* a Role, so its burnout cannot abandon; a scrubber that can't produce valid output over retries raises `TransientCallError` and **Halts** the chain (safety failure → no leak, no commit). Note: `planner_malformed` **halts**, not abandons (`PLANNER_SPEC.schema_burnout = "halt"`); the per-role schema-burnout policy is `Literal["halt", "abandon"]`.
_Avoid_: `repair-burnout` (the optimus spelling is `repair_burnout`), `output_transform_malformed_*` (no such reason — transform burnout Halts).

**Setup brief**:
The `AGENTS.md` file `comfy-opt import` writes at the experiment target root. Concrete instructions for an LLM agent (or a careful user) to inspect `template.json` and the surfaces, author the goal, set freezes, author the trusted sidecar and write the bindings file. comfy-opt does no auto-detection — setup is agent-assisted by design. Steps for identifying the model family and choosing domain skills join the brief when the skills feature lands.

**Repair loop**:
The bounded in-iteration retry triggered by `repair_target: "repair"`. Cap: 3 attempts (optimus's `policy.stop_conditions.repair_attempts_cap`). On burnout the iteration is **abandoned** with reason `repair_burnout`; a marker commit is written. The proposer reuses its normal agent with a `RepairContextProvider` (optimus-side, wired into `patch_proposer_executor`) injecting the original plan, the failure evaluator's repair direction, and prior failed repair attempts.

**Repair target**:
The failure evaluator's routing decision: `"repair"` → loop back to proposer with the original plan + repair direction, no `success`/`revise` commit; `"revise"` → commit with `CLO-Outcome: revise` and let the planner revise next iteration. The judgment is interpretive and reads the full evidence — there is no mechanical "did ComfyUI accept the graph" seam.

**Result router**:
A deterministic optimus executor that calls `adapter.has_comparable_output(runner_output)`. `True` → plugin evaluator → success evaluator → commit (`success`). `False` → failure evaluator, whose `repair_target` then dictates either back-to-proposer (no commit) or commit (`revise`).

**`has_comparable_output`**:
The adapter-defined boolean function the **Result router** consults. For comfy-opt: `True` iff `comfy_error` is absent from `RunnerOutput.artifacts` and at least one replica decoded cleanly. Partial-replica iterations (e.g. 3 of 4 decoded; 1 OOMed) still return `True` — the plugin evaluator scores the decoded ones. `False` only for *iteration-level* faults: unreachable ComfyUI, graph-rejection, runtime error that took down every replica, or every replica's output failed to decode.

**Proposer check rules**:
The closed enum used by the **Proposer precheck** (mechanical layer). `frozen_key_touched`, `freeze_list_drift`, `node_id_renumbered`, `surface_template_inconsistency` are deterministic findings from `adapter.proposer_precheck`. `broken_connection`, `missing_model`, `illegal_value` are findings the **Proposer critic** additionally calls out (in prose, not as enum values — the enum is for the mechanical floor only). Repeated-seed-clamp signals live in the runner's `seed_clamp_warning` artifact and the planner reads them; the critic emits free prose for any other class of legality concern, so no escape-valve enum is needed.

**Proposer precheck**:
The mechanical pre-check layer of the **Proposer check**. Pure Python, no LLM. Reads `git diff <parent>..HEAD`, the freeze list, `goal.yaml.pinned_inputs`, and surface-yaml schema; builds internal **ComfyObjection**s and returns them down-projected to optimus's `list[ProposerCheckObjection]` (`{severity, message}`). Adapter hook: `proposer_precheck(diff_text, ctx) -> list[ProposerCheckObjection]`. Optimus flattens any non-empty list into the proposer's **Feedback** (severity ignored, no tiered gating); empty list lets the check proceed to the **Proposer critic**. Optimus-side floor helper (surface + syntax compliance, non-suppressible, runs before this hook): `core/proposer_precheck.py`.

**Proposer critic**:
The advisory LLM-prose layer of the **Proposer check**. One LLM call per check attempt, made via `typed_call`. Reads diff + the **Proposer precheck**'s objections + freeze list + commit message + `comfy_workflow_inspector` + the **ComfyUI graph-shape check**. Emits free prose objections; **no structured-output schema, no own retry, no own burnout reason** — its retry budget is the patch_proposer Role's loop budget per ADR-0011. Invoked via `adapter.proposer_check(diff, ctx, plan, prior)`; output is appended to the precheck objections to form one **Feedback** block.

**Scaffold check**:
The plugin-shape check that confirms a plugin can run at all: live ComfyUI reachable, MCP launchable, `template.json` round-trips against `source.json`, surface files coherent, freeze-list refs are real node/key pairs, declared model files exist. A declared model file is a string value the template gives to a model-file input name (a checkpoint, LoRA, VAE or similar loader input), and it exists when ComfyUI lists it under any model type. Reachability is probed first: with ComfyUI unreachable the check returns the one unreachable error and checks nothing else. Only error findings are scaffold errors; warnings are not. It never writes to the target. Static, one-shot. Called by `clo scaffold-check` and at chain-start; comfy-opt also runs it at `comfy-opt import` time as a fail-fast (scaffold-then-warn — the `clo/` directory is written even on failure so the user can fix piecewise). Adapter hook: `scaffold_check(plugin_dir, manifest)`. comfy-opt modules: `core/scaffold_check.py` for the findings and `adapter.py` for the hook. Distinct from every other use of "validate" in the system.

**ComfyUI graph-shape check**:
The MCP server's structural check of an assembled API workflow against live ComfyUI's node catalog. Used by **Scaffold check** (template round-trip), by the **Proposer critic** (legality probe on the proposed diff), and at runner submission time. Not ours; the facade owns the tool and action name. It reports in prose and does not check numeric ranges or value types, which ComfyUI's own submission check does. In comfy-opt prose, always called "the ComfyUI graph-shape check" — never "validation" alone — to avoid colliding with the four other "validate" uses.

**Tunable / Frozen**:
Per-parameter optimization status. Default tunable. Precedence: **Goal spec** pinned > `policy.yaml.platform_policy.tuning` frozen list > tunable. Enforced by the **Proposer check** via comfy-opt's prompt addendum and the mechanical pre-check. Orthogonal to **Trusted**: a tunable surface field may contain a **Trusted reference** (`{{name}}`) — the field stays editable (the proposer composes around the handle, may move or drop it) while the value behind the handle stays hidden. Trust hides *values*, not *fields*; it is not a freeze source. (A trusted *pinned-input* value is frozen, but because it is pinned.)

**Evaluator pipeline**:
The ordered sequence of stages comfy-opt runs to score one **Iteration**. Split across the runner/evaluator boundary: **`runner.py`** executes ComfyUI submission, completion polling, and artifact collection; **`evaluator.py`** runs frame sampling → objective metrics → VisualAnalyst → cross-segment analysis → aggregation → `EvaluationResult` assembly. Stage configuration from `manifest.platform_config.evaluator`. The **Output transform** does not live in this pipeline — it runs at the agent-evaluator output boundary via `adapter.post_process`, after the agent_evaluators have read the untransformed `EvaluationResult` / `RunnerOutput`.

**Objective metrics**:
The five deterministic image measures the **Plugin evaluator** takes from each decoded output with Pillow: `sharpness`, `luminance_mean`, `luminance_std`, `clipped_dark`, `clipped_bright`, versioned together as `metrics-1`. Evidence beside the axis scores: never part of the blend, the aggregate metrics optimus reads, comparability or run state.
_Avoid_: "metric" alone for these — the primary metric and the aggregate metrics optimus reads are different things.

**Evaluator identity**:
The manifest's `evaluator` record `{version, kind, components}`: the pipeline version (`pipeline-1`), the kind (`stub` for the stub critic, `pipeline` otherwise, including a run no analyst judged; the historical `stub-1` version is the pre-identity stub) and the components that produced the scores (analyst implementation, its model and prompt version, metrics version). Identifiers only: never a base URL, a key or free text.

**Missing evidence**:
A per-output list of `{kind, target}` records naming evidence an output lacks. Kinds are closed: `replica_failed`, `analyst_not_configured`, `analyst_unavailable`, `analyst_malformed`, `not_judged`; `target` names the goal axis or element, or is null for the whole output. The manifest counts entries by kind. An unset local-tier key is reported as `analyst_not_configured`; `analyst_key_missing` is a run-level reason, not a kind.

**VisualAnalyst**:
The pluggable stage inside `evaluator.py` that judges media against the **Goal spec**, behind the `MediaCritic` protocol. Contract: in = one image + the analyst's view of the goal (axes and elements with their descriptions); out = a critique with an **Axis finding** per declared axis, a **Detected element** per goal element, issues, positive traits and an **Improvement pressure**. Shipped implementation `ChatVisionAnalyst` (`chat-vision`): one OpenAI-compatible chat call per dedupe group with the image inline and a JSON-schema response format, on the local tier. A stub critic serves tests only. Video implementations (contact sheet, ViT) are future work.

**Output-space constraint**:
The discipline that all VLM prose fields on `MediaAnalysisResult` (`AxisFinding.rationale`, `Issue.description`, `PositiveTrait.description`, `improvement_pressure`) describe observable media only — never workflow language (nodes, samplers, CFG, LoRAs, schedulers, parameter values). Free-form feedback is welcome inside that constraint. Established by the analyst's prompt; the default shipped **Output transform** prompt also lists workflow-language leakage as something to redact, but the transform is user-replaceable, so the analyst's prompt remains the primary line of defense. The structural expression of "plugin evaluator describes problems and pressures; planner prescribes fixes."

**AxisFinding**:
The analyst's per-axis verdict: `score` (0–1, higher is better per the **Goal axis** description) and `rationale` (short observable-media prose). Output-space-disciplined.

**Element detection**:
The analyst's per-element record, keyed by the goal element's name: `detection` (`present`, `absent` or `not_judged`) and a short observable-media `note`. The same shape covers required, optional and forbidden elements: bucket membership lives in the **Goal spec**, not in the detection.

**Improvement pressure**:
A forward-looking hint from the analyst — observable-media language describing what *direction* would help (e.g. "more visible brushwork would lift the painting feel"). Distinct from `issues` (diagnostic) and from planner output (prescriptive). Subject to the **Output-space constraint**.

**Segment**:
A `(start, length)` window inside a video, identified by stable `segment_id` (e.g. `"0.0-1.5"`) derived from `policy.platform_policy.evaluator.segments`. Carries its own per-segment `axis_scores`, `detected_elements`, `issues`, `positive_traits`, `improvement_pressure`. Whole-clip scores are aggregator-computed from segments; cross-segment `issues` exist for problems that span segments (e.g. continuity breaks).

**Output transform**:
An LLM-driven **Downstream transform** on the success_evaluator and failure_evaluator outputs that redacts trusted content from their prose. Invoked from `adapter.post_process(role, ctx, agent_output)` for `role in {"success_evaluator", "failure_evaluator"}`. **Its existence is derived, not toggled**: its prompt composes through the same layered `skills.yaml` machinery as the other prompt-bearing entries, but its activation and redaction data come from the **`goal.trusted.yaml`** sidecar through the generated `trusted-content` skill — the trusted `name: value` redaction pairs (always, when present) plus optional free-prose chunks like `scrub_mandate`. Sidecar present with trusted content → the skill mounts and the scrubber runs (even with no extra prose); sidecar missing or trusted fields empty/commented → transform is **identity (scrubbing skipped)**. There is no separate user-authored mandate file and no `enabled` flag — the sidecar is the single trust input (see **Trusted**). The model is configurable; the system-default transform contract is fixed infrastructure. The boundary is on agent-evaluator *outputs*: evaluators (local tier) legitimately read resolved trusted values, so their prose may echo trusted content; their outputs cross to the planner, proposer, and durable commit envelope, which run on the frontier tier / live in chain history — the transform is the seam that redacts that echo before it crosses. **Schema invariant** (system-enforced regardless of scrubber prompt): the scrubber may rewrite only the prose strings on an adapter-owned allowlist (`SuccessAnalysis.lesson`/`success_summary`, `FailureAnalysis.diagnosis`); every other field, including the **control-flow fields**, is sourced from the original — `FailureAnalysis.repair_target`/`repair_direction`/`revise_direction` can never be corrupted by the scrubber. The optimus schemas are plain strings, so comfy-opt cannot tag prose fields on them; the allowlist is adapter-owned and fails safe (an unknown new field is sourced from the original). With the framework's two-/four-field wire schemas (see **Success evaluator** / **Failure evaluator**) the protected surface is small but real: it keeps the routing decision safe from the redaction pass. Both error modes **Halt** (transform is not a Role, so it cannot abandon): transient (endpoint down) and output-shape burnout (malformed merge after retries) both raise to a chain Halt rather than leak unscrubbed content. See **Burnout**.

**Surface compliance**:
Two enforcement layers at different granularities, no overlap. (1) **Framework floor** — optimus's non-suppressible `check_surface_compliance` rejects any changed file not declared as a `SurfaceEntry` in `manifest.surface`. comfy-opt's `import` therefore declares **both** `surfaces/` (a `directory: true` entry) and `template.json` (a file entry) as surface entries, since the proposer edits both (value changes in `surfaces/`, structural mutations in `template.json`). File-level only — the floor permits *any* change to a declared file. (2) **comfy-opt precheck** — key-granularity freeze discipline (`3.cfg` frozen while `3.steps` tunable, pinned inputs, node-id stability) lives entirely in **Proposer precheck**, which reads the diff and objects at key level. The framework surface model cannot express key granularity (`policy.surface_constraints` is file/kind only), so freezes are **never** encoded there. Floor says *which files*; precheck says *which keys*.

**Mechanical decomposition**:
The link-vs-value rule: any node input shaped `[node_id, slot_index]` is a structural connection and never surfaced; everything else is a value and is extracted. Aggressive by default — every reasonable parameter becomes a yaml key. Relevance is a user policy decision (frozen list), not a decomposition decision.

**Prior terminal**:
The typed `IterationTerminal | None` field on `IterationInput` carrying the most recent iteration's terminal (`SuccessEvalOutput | FailureEvalOutput | AbandonSignal`). The planner reads this at iteration start, alongside chain history, to ingest "what just happened" before producing the next plan. Memory is planner-internal state; the planner renders history into prompt-ready form inline. An online distillation cache is documented as future work.

**Trusted**:
Content the **frontier roles** (planner, proposer) must never read — proprietary prompts, private model paths, confidential element/axis descriptions, PII. Enforced **structurally**, not by policing: trusted *values* are extracted to a sidecar (`goal.trusted.yaml`, `.gitignore`d, never in chain history) and the frontier roles see only **Trusted references** to them — there is nothing to leak because they never had the content. Three carriers: trusted **variables** (`{{name}}` handles in surfaces/prompts, values in the sidecar's `trusted_variables`), the **goal partition** (`Goal` non-trusted vs `TrustedGoal` trusted — the prompt, notes, style targets and axis and element descriptions a sidecar holds live trusted-only; names and weights stay non-trusted), and trusted **pinned-input values** (`pinned_inputs` flagged `trusted: true`, values in the sidecar's `pinned_input_values`). Three touchpoints, no enforcement layer on planner/proposer: (1) the `Goal`/`TrustedGoal` Pydantic partition (only the non-trusted half reaches frontier roles); (2) **Assembler** substitution of `{{name}}` → value at submission, inside the trusted boundary; (3) **Output transform** awareness via an injected skill generated from the sidecar at chain start, so it can scrub any trusted content the evaluators mention out of their prose before it crosses to frontier roles or durable history. Rests on the **Endpoint-tier split**: frontier roles run on hosted models and only ever see references + structural content; evaluators, VisualAnalyst, and proposer critic run on local models and may see resolved trusted values. There is **no** propagated `trusted` boolean, no `accepts_trusted` endpoint declaration, no in-RoleRunner wire check, and no mid-chain trust-Halt — those were rejected as having no carrier in optimus and unnecessary once trust is structural + role-identity-keyed.
_Avoid_: trust flag, trust propagation, wire check, inline masking.

**Trusted reference**:
The `{{name}}` handle a frontier role sees in place of a trusted value (or a structural reference like an axis label standing in for its hidden description). The handle is ordinary editable content — the proposer may compose around it, move it, or drop it — but the value it names lives only in the sidecar and is substituted by the **Assembler** at submission. The structural mechanism that lets a frontier planner reason over a confidential goal without ever holding the confidential content.

**Endpoint-tier split**:
The static, role-identity-keyed assignment of each LLM call to one of two endpoint tiers. **Frontier tier** (hosted, untrusted-content-forbidden): the planner and proposer only. **Local tier** (trusted-content-safe): success evaluator, failure evaluator, VisualAnalyst, proposer critic. comfy-opt's **RoleRunner** selects the framework roles' deployment by role (optimus's `DefaultRoleRunner` uses one deployment for all); the **VisualAnalyst** and adapter-internal `typed_call` sites take theirs from the same role-to-tier table. This per-role endpoint selection is the only surviving piece of the original endpoint topology; the trust *flag/wire-check/halt* machinery was dropped. Config: `platform_config.role_endpoints`.

**Trust audit log**:
A jsonl record at `trust_audit.jsonl` in the iteration's output directory (`<target>/clo/output/<chain run id>/<iteration id>/`), one line per LLM call across all Roles, the **VisualAnalyst** and adapter-internal `typed_call` sites; a standalone run's analyst calls land in its own run directory. Fields: role, endpoint (the base URL), `endpoint_tier` (`frontier | local`), `scrubbed` (whether the Output transform ran on this call's output), schema_retries, burnout_reason, outcome. Always-on; the forensic surface confirming frontier roles only ran on the frontier tier and that evaluator outflow was scrubbed, plus the lightweight signal for which roles burn out. Distinct from **Debug capture** (opt-in, captures content).

**Debug capture**:
An opt-in facility that captures full prompt + raw pre-`post_process` model output per LLM call for model-fit investigation. Enabled per-role via `policy.platform_policy.debug.capture_role_calls: list[role]` — empty list (default) = none, `["*"]` = all, named roles = those only. Applies to framework-side Roles via comfy-opt's **RoleRunner**, to the **VisualAnalyst** and to adapter-internal `typed_call` sites (proposer critic). Storage: `output_dir/<run-id>/<iter-id>/role_calls/<role>-<call-n>.json`. Capture content is always trusted; files are sinks — never re-readable by any role's context provider.

**RoleRunner**:
Comfy-opt's per-role wrapper around optimus's `classified_run` / `typed_call` machinery, returned from `adapter.role_runner(role)`. Responsibilities: (1) **Endpoint-tier split** — select the role's deployment by identity (frontier for planner/proposer, local otherwise); (2) **Trust audit log** record emission per call; (3) **Debug capture** when the role is enabled in policy. The **Output transform** is *not* invoked here — `post_process` is an optimus executor-level hook that fires after the runner returns (see **Output transform**). Optimus owns the LLM-call mechanics (schema retry, transient classification, `RoleHalt` / `AbandonSignal` mapping); the comfy-opt RoleRunner wraps those calls without reimplementing them.

**`typed_call`**:
Optimus's reusable structured-output LLM-call primitive, used by adapter-internal LLM calls that are not framework Roles. Comfy-opt invokes it from inside `adapter.proposer_check` (the **Proposer critic**). The **VisualAnalyst** does not use it. Provides schema retry, transient classification, and the typed `TransientCallError` / `StructuredOutputError` exceptions. Trust-check and audit-log wrapping happen adapter-side around each `typed_call` site, the same way they do inside the **RoleRunner**.

**EvaluationResult**:
The optimus-defined return value of `adapter.evaluate(runner_output, …)`. Fields: `aggregate_metrics: dict[str, float]` (includes the primary metric named in `policy.objective.primary_metric`) and `details: dict[str, object]`. The comparable/non-comparable signal lives in `has_comparable_output`, not on this object.

**RunnerOutput**:
The optimus-defined return value of `adapter.run(…)`. Holds raw artifacts (output file paths, stdout/stderr, exit info, ComfyUI response payloads) without interpretation. Consumed by `has_comparable_output` (to route) and by the **Plugin evaluator** (to score, when routed to success). For comfy-opt the `artifacts: dict[str, str]` bag carries, each value **JSON-encoded** under a stable key (`has_comparable_output` / `describe_runner_output` `json.loads` them): `replicas` (per-replica array of `{seed, output_paths, decoded, sha256, dedupe_group}`), `seed_strategy` (`{label, source}` — see **Seed strategy**), `comfy_error` (failure-path-only, phase-discriminated `{phase, node_id, message, raw}` where `phase ∈ {"submit","runtime","unreachable","decode","mcp"}`), and `_comfy_history` (internal forensic — full `/history` payloads, underscore-prefixed per optimus convention).

**Seed strategy**:
The runner's record of how seeds were chosen for the iteration's batch — `{label, source}` where `label` is `goal_pinned`, `clamped_for_isolation`, `random` or `no_seed_inputs` and `source` is the precedence step that decided it (`goal_pin`, `surface`, `random`, `none`). Lives in `RunnerOutput.artifacts["seed_strategy"]`; the **Plugin evaluator** copies it forward into `EvaluationResult.details["seed_strategy"]` on the success path. Lets the **Success evaluator** and **Experiment planner** distinguish observed variance from seed variation vs. VLM nondeterminism.

**Dedupe group**:
The runner's per-replica grouping by output `sha256`. Replicas with byte-identical artifacts (clamped seed, fully-cached graph) share a `dedupe_group` integer, numbered from 0 in order of first appearance; the **Plugin evaluator** scores each unique group once and propagates the score to all members of the group. Avoids paying the VLM cost N times for an iteration that produced one unique result.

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
The npm-distributed `comfyui-mcp` package (MIT, by artokun), pinned to an exact version by ADR-0008 and launched with `npx`. comfy-opt's adapter calls it for workflow submission, the graph-shape check, node-catalog and model listing, job state, history, output retrieval and logs. A read-only set of capabilities is exposed to the LLM agent roles, restricted by action rather than by tool name; workflow-mutating capabilities are never exposed to agents (the proposer edits files directly under the no-patch model). Upstream facts live in `docs/primer-comfyui-mcp.md`.

## Relationships

- An **Optimus chain** contains many **Iterations**, each terminating in a commit with an **Outcome**.
- An **Iteration** evaluates one **Surface configuration** via one **Batch** of **Seed replicas**.
- The **Plugin runner** submits the **Surface configuration** to **Live ComfyUI** and emits a **RunnerOutput**.
- The **Result router** consults `has_comparable_output(RunnerOutput)` to dispatch the **Plugin evaluator** + **Success evaluator**, or the **Failure evaluator**.
- A **Role** wraps an LLM call with retry and (optionally) a **Check**. The **Patch proposer** is the only role with an external check (the **Proposer check**); the others rely on schema-level retry only.
- A **Downstream transform** operates on a Role's output without feedback; the **Output transform** is comfy-opt's only instance.
- **Transient failure** burnout **Halts** the chain; **Output-shape failure** burnout **Abandons** the iteration.
- The **Goal spec** lives in the **Experiment target**, not in comfy-opt.

## Example dialogue

> **Dev:** "When the runner produces a **Batch**, are those distinct candidates we pick the best from?"
> **Domain expert:** "No — a **Batch** is N **Seed replicas** of one **Surface configuration**. We batch to avoid over-correcting on a single random trial, not to do selection. Selection between configurations is what optimus iterations are for."

> **Dev:** "If the workflow rejects, what signals that downstream?"
> **Domain expert:** "The **Result router** asks the adapter `has_comparable_output(runner_output)`. A rejection makes that `False`, which sends the iteration to the **Failure evaluator**. The failure evaluator then decides whether this is a `repair` (back to proposer, no commit yet) or a `revise` (commit with `CLO-Outcome: revise`)."

## Closed questions

- **Workflow-running strategy**: assemble-and-submit. The runner deep-merges `surfaces/*.yaml` over `template.json` and submits the resulting API dict to ComfyUI via the MCP server. Saved-workflow + parameter-overrides was rejected (poor fit with the no-patch / files-as-truth model).
- **Structural mutations scope**: core, not deferred. The proposer may edit `template.json` (add/remove nodes, rewire connections) when surface edits are insufficient; decomposition is an *onramp*, not a constraint.
- **Export model**: build a new UI workflow from the winning API state. `source.json` informs layout for surviving node IDs but is not a structural template.
- **MCP server**: the `comfyui-mcp` server via npm, at the version ADR-0008 pins. Skills (domain markdown) vendored and re-curated from the same upstream rather than referenced via GitHub clone — single-source install.
- **Patch artifact**: there is no separate `Patch` object. The proposer edits the worktree directly; the proposer-check inspects `git diff <parent>..HEAD`.

## Disambiguation rules

- "candidate" — do not use. A **Surface configuration** is what the proposer produces; a **Seed replica** is what ComfyUI executes.
- "generation" / "population" / "evolutionary" — do not use. Optimus is a single linear chain, not a population-based search. Cross-chain exploration, if any, is done by an external system running multiple optimus chains and is outside comfy-opt.
- "evaluator" — always disambiguate. The adapter's evaluator stage (`comfy_opt.evaluator`) is the **Plugin evaluator**; the agent roles are **Success evaluator** / **Failure evaluator**.
- "passed" — do not use. The comparable/non-comparable signal lives in `has_comparable_output`.
- "analyst" — do not use as a role name. The agent roles are **Success evaluator** / **Failure evaluator**. The **VisualAnalyst** is the deterministic stage inside the plugin evaluator.
- "burnout" vs "halt" — distinct. **Halt** is the transient outcome (chain-level, no commit); **Burnout** is the output-shape outcome (iteration-level, abandoned commit).
- **Bare "validate" / "validation" is banned in prose unless qualified.** Five distinct things share the word: (1) **Scaffold check** (plugin-shape, `adapter.scaffold_check`); (2) Manifest/policy schema parse (Pydantic `model_validate` at load — never just "validate"); (3) **Proposer precheck** (mechanical layer, `adapter.proposer_precheck`); (4) **Proposer critic** (advisory LLM layer, `adapter.proposer_check`); (5) **ComfyUI graph-shape check** (the MCP server's structural check).
