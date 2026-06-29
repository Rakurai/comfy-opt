# PRD: comfy-opt — ComfyUI Workflow Toolkit (with optimus adapter)

> comfy-opt is an **external** `PlatformAdapter` that subclasses optimus's `BasePlatformAdapter` (the no-op-defaults base). It registers as `platform: comfy-opt` via the `clo.platforms` entry point, distinct from `CLISubprocessAdapter` (the framework's built-in concrete adapter for the two-script `clo/runner.py` + `clo/evaluator.py` plugin contract). The two adapters have **different plugin layouts** by design — there is no framework-wide plugin layout. comfy-opt's layout (`template.json` + `surfaces/` + `goal.yaml` + `clo/`) is comfy-opt's; `CLISubprocessAdapter`'s layout (`clo/runner.py` + `clo/evaluator.py`, scaffolded by `clo scaffold`) is its.

> **Scope.** comfy-opt is fundamentally a ComfyUI workflow toolkit (UI↔API, decomposition, runner/evaluator primitives). The optimus adapter is the first consumer; the docs use that lens because it is currently the only one. This document covers protocol conformance with optimus, schemas, file layout, modules, MCP integration, and the Output transform boundary. The *content* of the LLM-driven roles — prompt addenda, mutation taxonomies, failure-pattern catalogs, skill files — lives in [`agent-design.md`](agent-design.md), iterated separately. Adapter contracts referenced from there are owned here.

## Problem Statement

A user has a ComfyUI workflow that produces an image or video they want to be better — sharper, more on-prompt, fewer artifacts, more on-brand. They have intuitions about what to tune (prompts, sampler settings, models, LoRAs), but iterating manually means open-ComfyUI → tweak a node → press queue → watch → judge → repeat for hours per dimension. There is no closed loop and no memory across attempts.

`optimus` provides the closed loop in the abstract — it knows how to run a chain of experiments backed by git commits — but it has no concept of ComfyUI. It cannot translate a structured visual-quality goal into mutations of a ComfyUI workflow, cannot evaluate generated media, and cannot diagnose ComfyUI-specific failure modes.

The user does not want to learn the optimus framework, write platform glue, or fork its prompts. They want to point a tool at their workflow file and a description of what "good" looks like, then come back later to a better version.

## Solution

**comfy-opt** is the ComfyUI **PlatformAdapter** for optimus. It accepts a UI-format workflow and a structured **Goal spec**, drives an optimus chain that mutates the workflow toward the goal, and exports the winning result back to UI format.

The user-facing flow uses two CLIs — `comfy-opt` for workflow-shape commands, `clo` for chain operations:

```
1. comfy-opt import flow.json ./my-experiment        # UI → API + decompose + scaffold + write AGENTS.md
2. <agent-assisted setup using ./my-experiment/AGENTS.md>
   - inspect template.json, identify model family
   - choose domain skills, edit clo/skills.yaml
   - write goal.yaml (axes, weights, elements)
   - optionally edit policy.yaml's tuning section to freeze parameters
3. clo optimize ./my-experiment                      # run the optimus chain (uses comfy-opt adapter)
4. comfy-opt export ./my-experiment ./flow_optim.json  # winning API result → UI
```

**Two CLIs by design.** `comfy-opt` ships only the workflow-specific commands (`import`, `decompose`, `export`, `skills show`). Chain operations (`optimize`, `status`, `history`, `show`, `apply`, `evaluate`, `scaffold-check`) are `clo` — comfy-opt does not re-export them. Each tool owns the commands native to its conceptual scope; this matches ADR-0002's adapter-shape boundary on the CLI surface. `clo scaffold` is **not** comfy-opt's scaffolder — it scaffolds the `CLISubprocessAdapter` plugin layout (`clo/runner.py` + `clo/evaluator.py`) and is for users plugging optimus into the two-script CLI-subprocess contract. comfy-opt users run `comfy-opt import`. The two activities are distinct.

Behind the surface:

- **Decomposition** is mechanical and acts as an *onramp*: every non-connection input on every node is extracted into a per-node entry in a yaml file under `surfaces/`, so the proposer's first-line edits land in human-scannable yaml and `git diff` reads cleanly. The original workflow is preserved as `source.json`; the API-format graph is preserved as `template.json` and remains the proposer's canvas — it is mutable, the proposer may add/remove nodes and rewire connections when surface edits are insufficient. (See [ADR-0003](adr/0003-mechanical-decomposition-policy-driven-tunability.md).)
- **Tunability** is policy: every surfaced parameter is tunable by default. The user freezes anything they want untouched in `policy.yaml`'s `platform_policy.tuning` section. Goal-spec pins (e.g. fixed seeds) override policy.
- **The optimus chain** runs the restructured workflow: `planner (reads prior_terminal + chain history) → proposer (with proposer check) → runner → result_router → (success_evaluator | failure_evaluator) → commit`. Four LLM-driven primary roles (`patch_proposer`, `success_evaluator`, `failure_evaluator`, `experiment_planner`) plus the proposer's check (which combines a mechanical pre-check with one advisory LLM call) and an optional Output transform on the two evaluators' outputs. Memory is planner-internal state (the planner ingests `prior_terminal` at iteration start). The router consults `adapter.has_comparable_output(runner_output)` to choose a path. (See [ADR-0005](adr/0005-split-evaluators-and-interpretive-failure-routing.md).)
- **The plugin ships two scripts** under `clo/`: `runner.py` (submits to ComfyUI, collects artifacts, emits `RunnerOutput`) and `evaluator.py` (runs the rest of the evaluator pipeline, emits `EvaluationResult`). The `evaluator.py` only runs on the success path; the failure path reads `RunnerOutput` directly. comfy-opt ships these two scripts of its own design; their existence is *coincident* with `CLISubprocessAdapter`'s `clo/runner.py` + `clo/evaluator.py`, not derived from it. comfy-opt's `runner.py` invokes the live ComfyUI server via the artokun MCP client; `CLISubprocessAdapter` is uninvolved.
- **The evaluator pipeline** is multi-stage. Its trust boundary is not inside the pipeline; it sits at the **outputs** of the agent-evaluators downstream, where comfy-opt's adapter runs a sidecar-derived **Output transform** (scrubber) via optimus's `PlatformAdapter.post_process` hook when `goal.trusted.yaml` declares trusted content. (See [ADR-0007](adr/0007-evaluator-as-multi-stage-pipeline.md).)
- **A live ComfyUI instance is required** for the entire system. comfy-opt does not duplicate ComfyUI capabilities (graph validation, node catalog, model listing). (See [ADR-0002](adr/0002-platform-adapter-and-skill-composition.md).)

## User Stories

### Setup and import

1. As a ComfyUI user, I want to import a UI-format workflow JSON and have it converted to API format automatically, so that I never edit the API JSON by hand.
2. As a ComfyUI user, I want my original UI workflow preserved unchanged in `source.json`, so that I can always recover the layout I started with.
3. As a ComfyUI user, I want every reasonable parameter on every node extracted into a yaml file under `surfaces/`, so that I can see what is available to tune before I run the optimizer.
4. As a ComfyUI user, I want surfaces grouped into a small set of files (e.g. `prompts.yaml`, `sampler.yaml`, `model.yaml`), so that the file layout is human-scannable.
5. As a ComfyUI user, I want each surfaced node to live in exactly one surface file, so that there is no ambiguity about which file controls what.
6. As a ComfyUI user, I want the import command to commit the experiment target as a git repository, so that optimus can chain from a clean baseline.
7. As a ComfyUI user, I want to re-run decomposition later (`comfy-opt decompose`), so that I can refresh surfaces without re-importing if I change my mind about grouping.
7a. As a ComfyUI user, I want `comfy-opt import` to drop a **Setup brief** (`AGENTS.md`) into the experiment target, so that an LLM agent (or a careful user) can read concrete instructions for inspecting `template.json`, identifying the model family, choosing domain skills, editing `clo/skills.yaml`, and tuning `goal.yaml`. comfy-opt does **not** auto-detect families or guess defaults — setup is agent-assisted by design (no fallback, no half-baked pattern matching). The brief is committed alongside the scaffolded `clo/`.

### Goal specification

(Field-level semantics — what `required_elements` etc. *mean* to the agents — are covered in [agent-design.md](agent-design.md). Stories here are about loading, validation, and pin-precedence mechanics.)

9. As a ComfyUI user, I want to specify priority weights as relative ratios that sum to anything, so that I do not have to do arithmetic to make them sum to 1.0.
10. As a ComfyUI user, I want unknown top-level keys in `goal.yaml` to be preserved as raw context (`Goal.extra_context`) rather than dropped, so that I can leave free-form notes for the LLM agents to read. These extras are **non-trusted** and may reach the frontier planner/proposer; confidential prose belongs in `goal.trusted.yaml`, not loose top-level keys. The scaffold check warns when a long prose value lands in a top-level extra so it is not leaked to the frontier tier by accident.
11. As a ComfyUI user, I want to declare `task_type: text_to_video` (or `text_to_image`), so that the plugin evaluator runs the right metrics and the agent evaluators use the right prompts.
12. As a ComfyUI user, I want to pin a specific node's parameter (e.g. seed) in `goal.yaml`, and have that pin override any policy freeze and any proposer mutation, so that the optimizer never varies it.

### Tuning policy

13. As a ComfyUI user, I want every surfaced parameter tunable by default, so that I can press go without configuring anything.
14. As a ComfyUI user, I want to freeze specific node/key pairs in `policy.yaml`'s `platform_policy.tuning` section, so that I can lock parameters I do not want the optimizer to touch.
15. As a ComfyUI user, I want freezes at key granularity (e.g. "freeze `cfg` on node 3 but let `steps` change"), not just at file granularity, so that I can be precise about which knobs are off-limits.

### Optimization run

16. As a ComfyUI user, I want each iteration to run multiple seed replicas of the same surface configuration, so that I do not over-react to one unlucky random trial.
17. As a ComfyUI user, I want the plugin evaluator's per-replica scores aggregated by median (with std/range available in `details`), so that one bad seed does not torpedo a good configuration.
17a. As a ComfyUI user, I want the proposer to be allowed to **clamp a seed within a single iteration** (e.g. to isolate the effect of a CFG change), but not to develop a multi-iteration chain on a clamped seed — that is single-trial randomness laundering, not learning. The runner detects the multi-iteration pattern and emits `seed_clamp_warning` in `RunnerOutput.artifacts`; the planner reads the warning as hypothesis-level signal (the proposer's check does not inspect history).
17b. As a ComfyUI user, I want the runner to report its **seed strategy** as `{label, source}` in `RunnerOutput.artifacts["seed_strategy"]` and the plugin evaluator to copy it forward into `EvaluationResult.details["seed_strategy"]` on the success path, so that the success evaluator, failure evaluator, and planner can tell whether observed variance came from seed variation or VLM nondeterminism. The bag-side location ensures it is also available on the failure path where no `EvaluationResult` exists. Strategy label is the strongest precedence step that resolved any detected seed input: `goal_pinned` (all seeds came from `goal.yaml.pinned_inputs`), `clamped_for_isolation` (≥1 seed pinned at the surface-yaml level by the proposer or user), or `random_xN` (no seed-input overrides; runner drew all replicas).
17c. As a ComfyUI user, I want the runner to sha256-hash every output file across replicas and assign a `dedupe_group` integer per replica, so that the plugin evaluator scores each unique group once and propagates the score — no VLM cost paid N times for byte-identical clamped-seed outputs.
18. As a ComfyUI user, I want a low-quality result to commit normally with `CLO-Outcome: success` and a low primary metric, so that the planner sees the negative evidence and can learn from it. (No quality threshold gates exist — see [ADR-0006](adr/0006-no-quality-threshold-hard-gates.md).)
19. As a ComfyUI user, I want runs that fail at the iteration level (ComfyUI unreachable / rejected the workflow / every replica's runtime errored / every replica's output failed to decode) to be routed to the failure evaluator (`has_comparable_output` returns `False`), which then either loops back to the proposer for repair (no commit) or commits with `CLO-Outcome: revise` based on its interpretive judgment. Per-replica failures with sibling successes route to the success path (see story 19a).
19a. As a ComfyUI user, I want partial-replica iterations (e.g. 3 of 4 replicas decoded; 1 OOMed) to route to the success path with `has_comparable_output == True` and the plugin evaluator scoring only the decoded replicas, so that one flaky seed does not torpedo a useful iteration. `EvaluationResult.details["replica_count"] = {decoded: N, total: M}` makes the partial-batch context visible to the success_evaluator. Per-replica reasons live in `RunnerOutput.artifacts["replicas"][i].error: str | None`.
19b. As a ComfyUI user, I want the plugin evaluator to surface a **replica-instability summary** in `EvaluationResult.details["replica_instability"]` whenever the iteration ran ≥2 decoded replicas, so that the success_evaluator and planner can tell when a median score hides a bimodal "half excellent, half collapsed" distribution. Bimodality is detected on the per-replica `weighted_axes_replica` distribution via a simple two-mode test (gap between top half's min and bottom half's max exceeds a configurable fraction of the overall range — default 0.3); the summary records `{std, range, decoded_count, total_count, worst_axis_spread, bimodality_warning: bool}`. Median aggregation is preserved (ADR-0006 stands); this is a diagnostic flag the planner reads, not a routing input.
20. As a ComfyUI user, I want intermediate generated artifacts saved under `output/<run-id>/<iter-id>/` per iteration, so that I can inspect them later to verify the optimizer's judgments. `comfy-opt import` `.gitignore`s `output/` alongside `goal.trusted.yaml`, so raw media, the trust audit log, and debug captures (all of which may hold resolved trusted content) never enter chain history. The commit envelope itself carries only the scrubbed agent-evaluator output (success or failure) plus the numeric `aggregate_metrics` it summarized; the unscrubbed `EvaluationResult`, raw `RunnerOutput`, stdout/stderr, and heavy artifacts stay on disk.
21. As a ComfyUI user, I want the system to require a running ComfyUI instance and fail clearly if it is not reachable, so that I am not surprised by silent fallbacks.
22. As a ComfyUI user, I want **Burnout** iterations (proposer-check burnout, repair burnout, schema-malformed burnouts on the proposer/success/failure roles) to produce **marker commits** with `CLO-Outcome: abandoned` and a `CLO-Abandoned: <reason>` trailer, so that the chain history records why we stopped trying that direction. All abandons count toward `policy.stop_conditions.max_abandoned_iterations`. (Output-transform failure is not an abandon — it Halts; `planner_malformed` Halts too. See § Failure classification.)
22a. As a ComfyUI user, I want **Transient failures** (LLM endpoint unreachable, MCP server crash, transport burnout) to halt the chain instead of producing abandon commits, so that a configuration problem surfaces clearly instead of being papered over by repeated abandons. Halts exit non-zero with a structured error; no commit is written.
22b. As a security-conscious ComfyUI user, I want trusted content kept from the frontier roles (planner, proposer) **structurally** — confidential values live in `goal.trusted.yaml`, the frontier roles see only references, and the **RoleRunner** routes each role to its tier's endpoint by identity — so the guarantee holds by construction with no runtime wire check to misconfigure. The audit log (`output/<run-id>/<iter-id>/trust_audit.jsonl`) records, per call, the role, endpoint, tier, and whether output was scrubbed. (See [ADR-0013](adr/0013-trust-topology.md).)

### Evaluation

23. As a ComfyUI user, I want video segmented into user-configured `(start, length)` windows and scored per segment, so that I can see when in the video failures occur.
24. As a ComfyUI user, I want the `VisualAnalyst` stage inside `evaluator.py` to be replaceable behind the `MediaCritic` protocol, so that I can swap in a video-native ViT later without changing the rest of the pipeline.
25. As a security-conscious ComfyUI user, I want trusted content I declare in `goal.trusted.yaml` to be redacted from both agent evaluators' prose (success_evaluator and failure_evaluator) by an **Output transform** before that prose reaches the planner, proposer, or the durable git commit — because the local-tier evaluators legitimately read resolved trusted values and could echo them onward. The transform is a normal skill-composed prompt entry; its *activation* and redaction inputs are derived from the sidecar. Trusted content present → the generated `trusted-content` skill mounts on the transform and the scrubber runs; no sidecar / no trusted content → identity. There is no `enabled` flag and no separate user mandate file. The control-flow fields (`repair_target` and the directions) pass through unchanged regardless of what the scrubber returns — that invariant is system-enforced, not prompt-trusted. See [ADR-0013](adr/0013-trust-topology.md) / [ADR-0007](adr/0007-evaluator-as-multi-stage-pipeline.md).
26. As a ComfyUI user, I want observation-space discipline (plugin evaluator describes problems; planner prescribes fixes) primarily enforced at the analyst's prompt — not as a schema check on `MediaAnalysisResult`, and not as a contract the Output transform must guarantee — so that the discipline is local to the role that controls the prose, while the sidecar-derived Output transform stays focused on trusted-content redaction. (Prose-level "what should `improvement_pressure` *say* to be useful" lives in [agent-design.md](agent-design.md).)
27. As a ComfyUI user, I want objective metrics (blur, brightness, flicker) computed deterministically alongside the VLM critique, so that scoring is stable when the VLM is noisy.
28. As a ComfyUI user, I want the VLM endpoint, output-transform configuration, and segment policy all configurable in `manifest.platform_config` and `policy.yaml`, so that I do not have to fork comfy-opt to retarget the evaluator.

### Agent integration (mechanics only)

(Per-role *content* — prompt addenda, mutation taxonomies, failure-pattern catalog, skill files, summarization rules — is in [agent-design.md](agent-design.md). Stories here cover the contract surfaces the adapter provides.)

29. As a ComfyUI user, I want every LLM-driven primary role (patch_proposer, success_evaluator, failure_evaluator, experiment_planner) to receive a comfy-opt prompt addendum and per-role `ContextProvider` content from the adapter, so that domain knowledge is injected without comfy-opt constructing agents itself.
30. As a ComfyUI user, I want the **Proposer check** backed by a deterministic **Proposer precheck** (`git diff <parent>..HEAD` parsed against the freeze list and structural-mutation rules), so that mechanical violations are caught regardless of what the **Proposer critic** does. Rules are sourced from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs (see [ADR-0004](adr/0004-proposer-check-mechanical-precheck-and-critic-layer.md)). Implemented via `PlatformAdapter.proposer_precheck(diff_text, run)`. The precheck emits **ProposerCheckObjection**s for the mechanical rules (`frozen_key_touched`, `freeze_list_drift`, `node_id_renumbered`, `surface_template_inconsistency`).
30a. As a ComfyUI user, I want the **Proposer critic** to read the diff, the mechanical precheck objections, the freeze list, the proposer's commit message, and the comfy-opt-native workflow inspection (`comfy_workflow_inspector`) plus the **ComfyUI graph-shape check** output, but **not** the goal axis weights or analyst output — the check judges rule compliance, not strategic value, and mixing the two corrupts both. Strategic judgment is the planner's and success-evaluator's job. The critic emits free prose appended to the mechanical objections; both feed back to the proposer as one **Feedback** block.
30b. As a ComfyUI user, I want mechanical-precheck findings to be categorical and auditable internally while crossing the optimus seam in optimus's wire shape. comfy-opt builds an internal `ComfyObjection` (closed `rule` enum, `target`, `evidence_refs`) and down-projects it to optimus's wire `ProposerCheckObjection = {severity, message}` — the only two fields on the wire type. Severity is presentation-only and does not gate (optimus flattens every objection to its `message` and re-runs on any non-empty list). The **Proposer critic** does **not** emit categorical objections — it emits prose bullets the proposer reads. There is no "out_of_band escape valve" enum value; novelty is just prose. The `ProposerCheckObjection` type lives in optimus's `clo/models/abandon_envelope.py` and is re-exported from `clo/adapters`; comfy-opt imports it.
30c. As a ComfyUI user, I want proposer-check burnout (proposer's retry cap exhausted while the check kept rejecting) to write a marker commit with `CLO-Outcome: abandoned`, `CLO-Abandoned: proposer_check_burnout`, and the final mechanical objection set + LLM prose in the commit envelope, so that the next iteration's planner can see *why* the proposer kept being blocked.
31. As a ComfyUI user, I want both agent-evaluator outputs to flow through the adapter's `post_process` hook (where the **Output transform** runs when a sidecar declares trusted content), so that downstream consumers receive redacted prose without each agent having to opt in. With no trusted content the hook is identity. The transform redacts trusted *content* the evaluators echoed; there is no trust flag to clear (per ADR-0013).
31a. As a ComfyUI user, I want a **trust topology** that is structural: confidential values extracted to `goal.trusted.yaml`, frontier roles (planner, proposer) seeing only `{{name}}` references, and comfy-opt's **RoleRunner** routing each role to its tier's endpoint by identity (`role_endpoints`) — frontier for planner/proposer, local for evaluators/analyst/critic. No `accepts_trusted` flag, no bundle inheritance, no wire check; the guarantee holds because frontier prompts never contain trusted content. (See [ADR-0013](adr/0013-trust-topology.md).)
31b. As a ComfyUI user, I want a **trust audit log** at `output/<run-id>/<iter-id>/trust_audit.jsonl` recording one line per LLM call across all roles and adapter-internal `typed_call` sites (role, endpoint, `endpoint_tier`, whether output was scrubbed), so that I can confirm frontier roles only ran on the frontier tier and evaluator outflow was scrubbed — and see which roles burn out most often — without standalone telemetry. Always-on.
31c. As a ComfyUI user, I want an opt-in **debug capture** facility enabled per role via `policy.platform_policy.debug.capture_role_calls`, so that I can capture full prompts and raw pre-`post_process` model output for a specific role when investigating model fit. Captures land at `output/<run-id>/<iter-id>/role_calls/<role>-<call-n>.json`; capture content is always treated as trusted and never re-read by any role. (See [ADR-0014](adr/0014-debug-capture-facility.md).)

### Export and inspection

32. As a ComfyUI user, I want to export the winning iteration's API-format workflow back to UI format, so that I can open the optimized workflow in ComfyUI's web interface. Export *constructs a new UI workflow* from the winning API state — `source.json` is preserved as a reference for the user, not used as a layout target.
33. As a ComfyUI user, I want export to handle structurally-changed workflows (added/removed/rewired nodes) by laying out new nodes alongside preserved layout for surviving nodes, so that I do not have to manually rearrange the graph after the optimizer adds nodes.
34. As a ComfyUI user, I want to inspect the experiment chain at any iteration via optimus's existing `clo show` / `clo history` commands, so that I can see how the optimizer reasoned across the chain — including marker commits for abandoned iterations.

## Implementation Decisions

### Modules

Deep modules organized for testability in isolation:

- **`goal_schema`** — Pydantic discriminated union on `task_type`, partitioned into non-trusted `Goal = ImageGoal | VideoGoal` and trusted `TrustedGoal` (per ADR-0013). Unknown top-level keys are captured into a non-trusted `extra_context: dict[str, object]` rather than dropped (forward-compat free-form notes that reach agents as raw context); `extra="forbid"` on nested objects to catch typos. The loader partitions confidential fields (`prompt`, `negative_prompt`, per-axis/element descriptions, `style_targets`, `notes`) into `TrustedGoal`, leaving the non-trusted `Goal` with structural fields only (axis names + weights, structural pinned inputs, `extra_context`); trusted sidecar content supersedes top-level assumptions. Carries an ordered `axes` list (user-declared **Goal axes**: name + description + weight); the loader normalizes weights to sum to 1 and validates axis-name uniqueness. `axes` is required (≥1). No output-space regex enforcement here — observation-space discipline is established by the analyst's prompt (see ADR-0007).
- **`workflow_format`** — UI ↔ API translation. `ui_to_api(ui_json) -> ApiWorkflow` for import; `api_to_ui(api, source_ui_hint=None) -> ui_json` for export, which **constructs a fresh UI workflow** from the winning API state. Where node IDs survived from the original (`source_ui_hint`), preserves their layout positions; new nodes are auto-placed (minimal grid layout — algorithm choice is an open implementation question). Encapsulates LiteGraph widget-array ordering and link reconstruction.
- **`decomposition`** — `decompose(api_workflow) -> dict[surface_filename, SurfaceFile]`. Mechanical link-vs-value rule. Aggressive surfacing. One-node-one-file invariant. Initial grouping heuristic (e.g. CLIPTextEncode → `prompts.yaml`, KSampler → `sampler.yaml`, *Loader → `model.yaml`); a fallback `misc.yaml` for unrecognized node types.
- **`assembler`** — `assemble(template, surfaces) -> ApiWorkflow`. Trivial deep-merge keyed by node ID. Template stays runnable standalone. Invoked inside `runner.py` immediately before submission.
- **`tuning_policy`** — `load_tuning(policy, goal) -> FrozenSet[NodeKey]`. Resolves the precedence chain (goal pin > policy freeze > tunable). Exports `is_tunable(node_id, key)` for the proposer-check context provider and the proposer.
- **`comfy_client`** — Wraps the **artokun `comfyui-mcp`** server (npm package, launched via `npx comfyui-mcp`; see [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md)). Calls go through MCP for: workflow submission (`enqueue_workflow`), the **ComfyUI graph-shape check** (artokun's `validate_workflow` tool — distinct from `clo scaffold-check` and from the **Proposer precheck**; see CONTEXT.md), node catalog (`get_node_info`), model listing (`list_local_models`), queue/job status, system stats. Stdout/stderr capture for `RunnerOutput.stdout`/`stderr` is a runner-side responsibility (no MCP tool covers it). **Hard rule:** `comfy_client` is the *only* module in `comfy_opt/` that imports from or knows the artokun MCP tool schema. The runner, plugin evaluator, **Proposer precheck**, **Proposer critic**, agent prompts, context providers, and per-role MCP-tool allowlists (the latter via `comfy_skills`) all reach ComfyUI through this facade — no module reaches around it to call an artokun tool by raw name. Hedge for the realistic possibility that artokun changes shape (renames a tool, splits a parameter, deprecates `validate_workflow`, etc.); when that happens the change lands in one file and the rest of the codebase is unaffected. The fields are typed `str | None`: `None` means "this comfy-opt deployment cannot capture logs" (e.g. attached to a user-launched ComfyUI without the shim wired) and is *distinct* from `""` ("captured, empty"). When comfy-opt launches its own ComfyUI it captures the subprocess directly and returns a string; until the attach-mode shim lands (open item below), attach-mode returns `None`. Retry/backoff for transient unreachability. Raises typed errors that `runner.py` records on `RunnerOutput`.
- **`runner_script`** (the plugin's `clo/runner.py`) — Assembles surfaces over the template, detects seed inputs (INT-typed inputs whose key name matches `seed | noise_seed | rand_seed`, case-insensitive — a heuristic that holds for stock ComfyUI nodes but is brittle against custom nodes that use nonstandard names like `seed_number` / `control_seed`; the upgrade path is to consult `/object_info` for input metadata, see Open Items), resolves each seed input through the precedence chain (`goal.pinned_inputs` > `surfaces/*.yaml` override > runner draw from `Random(chain_seed ^ hash(iteration_id))`), draws `seed_replicas` replicas, submits each to ComfyUI via `comfy_client`, polls to completion, collects raw artifacts, hashes every output file (sha256), groups byte-identical replicas into a single `dedupe_group`, decode-probes every output, and emits a `RunnerOutput`. Also reads the parent commit's `seed_strategy` and emits a `seed_clamp_warning` artifact when the multi-iteration clamped-seed pattern fires. No interpretation, no scrubbing — `RunnerOutput` carries raw evidence the (trusted) evaluator agents need to read. Consumed by both `has_comparable_output` and the `evaluator_pipeline`. Writes heavy artifacts and a `runner_output.json` snapshot to `ExecutionConfig.output_dir` (the stable plugin-rooted path, **not** the per-iteration worktree). `RunnerOutput.artifacts` is optimus's `dict[str, str]`, so **every value below is a JSON-encoded string** under a stable key — `has_comparable_output` and `describe_runner_output` `json.loads` them; native lists/dicts would not satisfy the model. The bag follows a fixed comfy-opt schema:
  - `"replicas"`: JSON-encoded array of `{seed, output_paths, decoded, sha256, dedupe_group, error}`. Always present. `error: str | None` is the per-replica failure reason when `decoded == False` and a sibling replica decoded (per-replica fault); when every replica failed the same way the runner instead populates `comfy_error` and the per-replica `error` may echo or be `None`.
  - `"seed_strategy"`: JSON-encoded `{label, source}` (see CONTEXT.md "Seed strategy"). Always present.
  - `"seed_clamp_warning"`: JSON-encoded list of prose strings, present only when the runner detected a multi-iteration clamped-seed pattern (this iteration's `seed_strategy.label` is non-random and non-`goal_pinned`, and the parent commit's was the same). Read by the planner as hypothesis-level signal; not a check finding (see §"Proposer-check schema"). Absence is the no-warning signal.
  - `"comfy_error"`: JSON-encoded `{phase, node_id, message, raw}` where `phase ∈ {"submit","runtime","unreachable","decode","mcp"}`. Present iff this iteration is iteration-level-faulted (every replica failed the same way, or ComfyUI was unreachable, or graph rejected). Absence is the canonical "no iteration-level fault" signal — and is the gate `has_comparable_output` consults.
  - `"comfy_run_metadata"`: JSON-encoded `{server_url, prompt_ids, queue_position_at_submit, submitted_workflow_sha256, expected_output_node_ids, returned_output_paths, history_payload_sha256}`. Always present (one entry per replica via parallel arrays or one record per replica — whichever the runner finds cleanest). Records the forensic surface needed to (a) distinguish artifacts produced by this comfy-opt iteration from artifacts produced by a colliding ComfyUI session sharing the queue, (b) detect post-hoc that the workflow ComfyUI executed wasn't the workflow we submitted, (c) correlate `output/<run-id>/<iter-id>/replica-N/` files to the `/history` entry that produced them. The shared-queue UX problem (open item below) doesn't have a designed solution yet, but the data needed to detect and diagnose collisions is recorded unconditionally.
  - `"_comfy_history"`: JSON-encoded array of full `/history` payloads — underscore-prefixed per optimus convention, treated as internal forensic by the evaluator and exposed to agents only via the `comfy_eval_artifacts` skill on request.
- **`evaluator_script`** (the plugin's `clo/evaluator.py`) — Reads `RunnerOutput`, runs the evaluator pipeline (frame sampling → objective metrics → VisualAnalyst → cross-segment → aggregation), assembles an `EvaluationResult` (`aggregate_metrics` + `details`). Only invoked on the success path. Stage configuration from `manifest.platform_config.evaluator`. The **Output transform** does not live here — see ADR-0007.
- **`evaluator_pipeline`** — The library `evaluator.py` calls into. Orchestrates the six post-runner stages.
- **`visual_analyst`** — `MediaCritic` protocol; MVP implementation `ContactSheetVLMAnalyst` (4-frame contact sheets per segment, vision model call, structured-output enforcement with retry/repair). Future implementation `ViTAnalyst`. Returns the per-task discriminated `MediaAnalysisResult`.
- **`output_transform`** — the **Output transform** is a comfy-opt-internal LLM call (not an optimus role). Invoked by the adapter from `post_process(role, ctx, agent_output)` for `role in {"success_evaluator", "failure_evaluator"}`; identity for the other roles, and identity for evaluators when `goal.trusted.yaml` declares no trusted content (existence is sidecar-derived, not an `enabled` flag). Same invocation shape on both paths, parameterized by which framework schema it reads (`SuccessAnalysis` or `FailureAnalysis`); returns the same Pydantic instance with prose strings edited and control-flow fields sourced from the original.
  - **Prompt composition**: the scrubber's base template composes through the same layered `skills.yaml` machinery as the other prompt-bearing entries (ADR-0010), shipping `comfy_opt/skills/system/output-transform-contract.md` as the system-layer base. Its *activation* and redaction data come solely from `goal.trusted.yaml` (redaction pairs + optional `scrub_mandate` prose). This config picks only the endpoint, model, timeout, and retry caps. Configured against a locally-trusted endpoint by convention; users routing to a hosted API consciously accept that trust posture.
  - **System-enforced invariants** (independent of the rendered scrubber prompt): a defensive merge layer in `output_transform.py` reconstructs the returned instance by sourcing prose strings from the *transformed* output and every other field from the *original*. The optimus schemas are plain strings (ADR-0016), so the rewritable surface is an **adapter-owned allowlist** keyed by schema — `SuccessAnalysis → {lesson, success_summary}`, `FailureAnalysis → {diagnosis}`; comfy-opt cannot tag prose fields on schemas it accepts as frozen. The control-flow fields — `repair_target`, `repair_direction`, `revise_direction` — are off the allowlist and sourced from the original, so the scrubber can never corrupt the routing decision regardless of what it returns. The allowlist fails safe: any field optimus adds later is sourced from the original until comfy-opt explicitly allowlists it.
  - **Not invoked** inside `runner.py` or `evaluator.py` — the boundary is at agent-evaluator *output*, not input.
  - **Errors → chain Halt** (ADR-0007/0012). The transform is not a Role and cannot abandon; both a transient failure and a structured-output retry exhaustion raise `TransientCallError` to a Halt rather than emit unscrubbed prose. There is no `output_transform_error` failure mode in `RunnerOutput` — the transform runs at `post_process`, after the runner and the router, so it cannot appear there.
  - **Audit record** per call: `output/<run-id>/<iter-id>/output_transform.json` with role, input/output sha256, list of `edited_fields`, elapsed time, model, endpoint host. No before/after content is logged (would defeat the transform's purpose for users who configure it for confidentiality).
- **`frame_sampler`** — Video → frames per segment, contact sheet construction. ffmpeg + PIL.
- **`objective_metrics`** — Blur (Laplacian variance), brightness/contrast, frame-difference flicker proxy. Pure functions over loaded media.
- **`comfy_skills`** — The skill-and-tool surface available to the agent roles. Mechanical contract (here): per-role MCP-tool allowlists against the artokun server, plus a small set of comfy-opt-native read tools. The set of MCP tools is fixed by [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md):
  - **Per-role MCP allowlist** (read-only): proposer/planner get `get_node_info`, `list_nodes`, `list_local_models`, `analyze_workflow`; the **Proposer critic** additionally gets `validate_workflow` (the **ComfyUI graph-shape check**); agent evaluators get none. Workflow-mutation MCP tools are never exposed.
  - **comfy-opt-native read tools** (mechanical): `comfy_workflow_inspector` (reads `template.json`, summarizes structure, maps nodes to surface files), `comfy_goal_reader` (typed reader of `goal.yaml`), `comfy_eval_artifacts` (reads frames, contact sheets, per-segment scores from prior iteration's `output/`). `comfy_workflow_inspector` is distinct from artokun's `analyze_workflow`: `analyze_workflow` is live-ComfyUI structural analysis (the graph as ComfyUI sees it), while `comfy_workflow_inspector` reads comfy-opt's own layout and maps nodes to surface files — knowledge artokun does not have. Both exist under the current adapter contract.
  - The *prose-shaped* skill surface — vendored domain markdown re-curated per role under `comfy_opt/skills/` — is enumerated under § "User-editable layer vs. system core" below and designed in [agent-design.md](agent-design.md). Optimus's mechanical `patch_validator` skill covers generic `validate_syntax` / `diff_summary` / `validate_surface_compliance`; comfy-opt's freeze-list and structural-mutation rules require an additional adapter-side check (the **Proposer precheck**), sourced from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs (see story 30 and ADR-0004). The `diff-reader` skill (`read_diff` / `list_changed_files`) is exposed to the **Proposer critic**.
- **`agent_prompts`** — `PromptFragment` content and a single `context_provider(role, ctx, msg)` dispatcher for the four primary roles (`patch_proposer`, `success_evaluator`, `failure_evaluator`, `experiment_planner`), plus a `post_process(role, ctx, agent_output) -> agent_output` hook that the adapter installs (the success_evaluator and failure_evaluator hooks invoke the **Output transform** when a sidecar declares trusted content; other roles default to identity). Houses the **skill composer**: resolves system defaults + global + workflow + experiment `skills.yaml` layers per role, partitions entries into named skills vs. prompt addenda by frontmatter, renders the role's prompt around its `system-preamble.md` / `system-postamble.md`, and exposes the composed result via `prompt_fragment(role)`. Composition covers all seven prompt-bearing entries (four primary roles + VisualAnalyst + Proposer critic + Output transform). Composition runs once at chain start; skill files do not hot-reload mid-chain. See [agent-design.md § Skill composition](agent-design.md#skill-composition). Skill files / addenda may carry a `trusted: true` frontmatter flag; the composer mounts trusted skills only on local-tier roles and never on the frontier-tier planner/proposer, decided by role identity (per ADR-0013).
- **`role_runner`** — comfy-opt's per-role wrapper around optimus's call machinery, returned from `adapter.role_runner(role)`. Per role: (1) selects the role's deployment by **Endpoint-tier split** (frontier for planner/proposer, local otherwise — optimus's `DefaultRoleRunner` uses one deployment for all); (2) emits the **Trust audit log** record after the call; (3) applies **Debug capture** (ADR-0014) when the role is enabled in `policy.platform_policy.debug.capture_role_calls`. The **Output transform** is *not* invoked here — `post_process` is an optimus executor-level hook that fires after the runner returns. Optimus owns the LLM-call mechanics (schema retry, transient classification, halt/abandon dispatch); the RoleRunner wraps without reimplementing.
- **`typed_call_wrapper`** — a small helper applying the same endpoint selection + audit log + debug capture around adapter-internal LLM calls (the **VisualAnalyst** VLM call inside `evaluator_pipeline`, the **Proposer critic** call inside `proposer_check`). These are not Roles — they have no chain-level outcome — but they share the endpoint-tier and observability concerns. Used at every `typed_call` site comfy-opt owns.
- **`proposer_check`** — Houses the **Proposer critic** (the LLM-prose layer of the proposer check). The mechanical layer is `adapter.proposer_precheck(diff_text, run)`; the critic wraps a single agent call (no structured-output retry, no own burnout — see ADR-0004) and concatenates its prose findings to the mechanical objections. Plugs into optimus via `adapter.proposer_check(diff, ctx, plan, prior)` — the executor merge (proposer-check folded into `patch_proposer_executor`'s retry loop) is in place.
- **`core/scaffold_check`** — The **Scaffold check**. Shared logic invoked by both `comfy-opt import` (fail-fast at import time, **scaffold-then-warn** — `clo/` is written even on failure so the user can fix piecewise) and `adapter.scaffold_check(plugin_dir, manifest)` (called by `clo scaffold-check`). Checks: live ComfyUI reachable, MCP server launchable, `goal.yaml` parses, `template.json` round-trips against `source.json`, surface files coherent against template, freeze-list refs are real node/key pairs, declared model files exist (or live ComfyUI knows them). Not the diff-time **Proposer precheck**; not the **ComfyUI graph-shape check** MCP tool.
- **`adapter`** — `ComfyOptPlatformAdapter` subclassing optimus's `BasePlatformAdapter` (the no-op-defaults base from `clo.adapters`). Declares `platform_config_schema` and `platform_policy_schema` as class attributes (validated by the optimus registry at load time). Registered as `platform: comfy-opt` via the `clo.platforms` entry point in our `pyproject.toml` so users write `platform: comfy-opt` in `clo/manifest.json`. Wires every other module into the adapter contract; overrides only the hooks comfy-opt cares about (every advisory hook plus the four execution methods plus `role_runner`). Optimus owns agent construction inside the call machinery; comfy-opt contributes prompt fragments, context provider content, and the wrapping `RoleRunner`. Implements:
  - `scaffold_check(plugin_dir, manifest)` — calls into `core/scaffold_check`; requires a live ComfyUI per ADR-0002.
  - `run(plugin_dir, manifest, config) -> RunnerOutput` — invokes `clo/runner.py`.
  - `has_comparable_output(runner_output) -> bool` — `True` iff `"comfy_error"` is absent from `artifacts` and at least one entry in `artifacts["replicas"]` has `decoded == True`. Partial-replica iterations route to the success path (see story 19a); the plugin evaluator scores only decoded replicas. No ad-hoc field probing — all signal flows through the structured artifacts schema the runner populated. Override is required because the base's `exit_code == 0` default belongs to `CLISubprocessAdapter` and means nothing for comfy-opt's MCP-driven runner.
  - `describe_runner_output(runner_output) -> str` — **required override.** Renders the JSON-encoded `comfy_error` (phase, node-id, message), per-replica decode state, and log evidence into the prose the failure-evaluator prompt reads. The base default only lists artifact keys, which gives the failure evaluator no ComfyUI evidence to diagnose against.
  - `evaluate(runner_output, plugin_dir, manifest) -> EvaluationResult` — invokes `clo/evaluator.py`.
  - `proposer_precheck(diff_text, run)` — the **Proposer precheck** (mechanical layer). Emits `list[ProposerCheckObjection]` (see §"Proposer-check schema").
  - `proposer_check(diff, ctx, plan, prior)` — invokes the **Proposer critic** LLM call (via `typed_call`, wrapped by the trust check + audit log + debug capture helper); returns prose appended to the precheck objections.
  - `post_process(role, ctx, agent_output)` — dispatches on `role`; runs the **Output transform** for `success_evaluator`/`failure_evaluator` when a sidecar declares trusted content, identity otherwise. The transform redacts trusted *content*; there is no trust flag to clear.
  - `context_provider(role, ctx, msg)` — the single dispatcher returning per-role context content; comfy-opt routes on `role` internally.
  - `role_runner(role)` — returns comfy-opt's wrapping RoleRunner (see `role_runner` module above).
- **`cli`** — Thin Typer commands. comfy-opt ships only **workflow-shape** commands; chain operations are `clo`. Commands: `import` (UI→API + decompose + scaffold + write `AGENTS.md`), `decompose` (one-shot re-decomposition), `export` (winning API → UI), `skills show <role>` (renders the composed prompt for a role under the current workflow + branch, with per-entry provenance — same report logged at run start).

### Failure classification

Two distinct failure classes drive two distinct retry+burnout mechanisms. The split lives in CONTEXT.md (**Transient failure**, **Output-shape failure**, **Halt**, **Burnout**); this section ties it to concrete code paths.

| Class | Trigger | Retry policy | Burnout outcome |
|---|---|---|---|
| **Transient** | endpoint unreachable, transport timeout, auth misconfigured, OOM at endpoint | bounded retry-with-backoff at the call site | **Halt** the chain — no commit, exit non-zero, surface configuration problem |
| **Output-shape** | Pydantic schema rejected, model_validator rejected, **Check** rejected | retry-with-Feedback within the role's loop | **Burnout** — abandon iteration with named reason |

**Output-shape burnout reasons** — these are optimus's **closed** abandon enum; comfy-opt adds none. All count toward `policy.stop_conditions.max_abandoned_iterations`:

- `proposer_malformed` — proposer's own schema retry capped (`ProposerResult` malformed past retries).
- `proposer_check_burnout` — proposer's check kept rejecting; proposer-retry cap (`policy.stop_conditions.proposer_check_retry_cap`) hit.
- `repair_burnout` — failure_evaluator routed `repair` past `policy.stop_conditions.repair_attempts_cap`.
- `success_evaluator_malformed` — success_evaluator's `SuccessAnalysis` schema retry capped.
- `failure_evaluator_malformed` — failure_evaluator's `FailureAnalysis` schema retry capped.

Two things that are **not** abandon reasons:

- **`planner_malformed` HALTS, it does not abandon.** `PLANNER_SPEC.schema_burnout = "halt"` in optimus — a malformed `ExperimentPlan` past retries stops the chain (exit non-zero), it does not write an abandoned marker commit. (It is still a `RoleMalformedReason` member, but the planner's burnout policy is `halt`.)
- **Output-transform burnout is not in the enum.** The transform is not a framework Role, so it cannot abandon. A scrubber that can't produce valid output over retries raises `TransientCallError` and **Halts** (ADR-0007/0013) — emitting unscrubbed output would leak trusted content. There is no `output_transform_malformed_*` reason.

**Halt-class reasons** (chain-level stop, no commit, exit non-zero):

- Transient call burnout on any LLM call site (Roles, Output transform, adapter-internal `typed_call` sites — the Proposer critic excepted per ADR-0011).
- **Output transform burnout**: the scrubber's structured-output retry exhausted. It raises `TransientCallError` to a Halt rather than emit unscrubbed evaluator prose (ADR-0007/0013). The transform is not a Role, so this cannot abandon.
- **`planner_malformed`**: `ExperimentPlan` schema-retry exhausted. `PLANNER_SPEC.schema_burnout = "halt"` — the planner halts the chain, it does not abandon an iteration.

(There is no trust-violation halt: trust is structural, so there is no runtime mismatch to detect — per ADR-0013.)

The **Proposer critic** is exempt from this list — it has no structured-output contract, so it cannot produce a malformed-output burnout. Transient errors on the critic surface as prose feedback to the proposer (story 30) rather than chain-halts; that's a deliberate exception to the transient-burnout-halts rule, justified by the critic being advisory rather than load-bearing — documented at the framework boundary so it does not read like a bug.

**Adapter-detected categorical failures** (the **Proposer precheck** finds a `frozen_key_touched`, `node_id_renumbered`, etc.) are *not* a third class — they are a sub-kind of **Output-shape failure** (the **Check** rejected) and route to retry-with-Feedback inside the patch_proposer Role's loop. Two classes is enough.

The transient/output-shape distinction is surfaced in optimus's run-loop via typed `TransientCallError` / `StructuredOutputError` exceptions at the LLM-call boundary; comfy-opt's call sites raise and catch them per the same contract.

**ComfyUI-flavored failure routing.** Optimus owns the two-class taxonomy in the abstract; the *concrete* mapping of ComfyUI-flavored failures (MCP crashes, ComfyUI graph rejection, OOM, decode failure, model-file-missing, VLM unavailable, etc.) onto those classes lives in [ADR-0012](adr/0012-comfyui-failure-class-mapping.md). That ADR is the source of truth for which `RunnerOutput.artifacts["comfy_error"].phase` value goes where, when `has_comparable_output` returns `False`, and which failure-class the failure-evaluator's `diagnosis` prose should name (the failure-class taxonomy is prompt-side, not a wire enum — ADR-0016).

### Adapter lifecycle

Optimus invokes `adapter.context_provider(role, ctx, msg)` fresh at every executor invocation. `IterationContext` carries `manifest`, `policy`, `history`, `iteration_index`, `repair_attempts`, the `prior_terminal: IterationTerminal | None` field on `IterationInput`, plus the prior failure analysis on repair iterations. comfy-opt's pattern follows:

- **Provider content is computed fresh per executor invocation.** No persistent provider instances; no per-chain caches. `IterationContext` is the chain-level read source; `msg` is the per-role workflow message; anything else context content needs (worktree contents, baseline_eval, prior commit envelopes) is read from `manifest.plugin_root` filesystem and the chain's git history at construction time.
- **Skill composition runs once at chain start.** Composed per-role prompts are cached on the `ComfyOptPlatformAdapter` instance and returned by `prompt_fragment(role)` on every call. Skill files do not hot-reload mid-chain (per ADR-0010). Trusted-content load-time refusal happens here (per ADR-0013).
- **Output transform prompt loads once at chain start.** Same chain-start, no-hot-reload rule as skills. Mid-chain edits to the transform's prompt path do not take effect until the next `clo optimize` invocation.
- **Repair-context injection is optimus-side.** `RepairContextProvider` is wired into the proposer's executor and reads `IterationContext.repair_attempts` + the prior `FailureAnalysis` directly. comfy-opt's adapter does not reconstruct the equivalent.
- **The planner ingests `prior_terminal` at iteration start.** Memory is planner-internal state; the planner's prompt addendum directs it to render `prior_terminal` and chain history into prompt-ready form before producing the next plan. There is no separate post-commit memory step (per ADR-0011).

### Metric aggregation

`policy.objective.primary_metric` accepts either of two literal forms:

- `"weighted_axes"` (default) — the blend of axis scores by the normalized weights on `Goal.axes`. Computed: per replica `weighted_axes_replica = Σ (axis_scores[axis] × axis.weight)`; across replicas `weighted_axes = median(weighted_axes_replica)`. Median-of-blends order, not blend-of-medians, so each replica-level scalar is a real point in the iteration's distribution.
- `"axis.<name>"` — single-axis selection on a declared **Goal axis**. `aggregate_metrics["axis.<name>"]` is the median of that axis's per-replica scores; this is the value optimus's `derive_best_experiment` selects on.

The plugin evaluator populates `EvaluationResult.aggregate_metrics` with:
- `"weighted_axes"` — always present, computed as above.
- `"weighted_axes_std"` — standard deviation across replica-level blends.
- `"axis.<name>"` — one entry per declared **Goal axis**, the median of per-replica scores for that axis (so single-axis selection works without extra plumbing).

Forbidden / required elements ride as user-declared **Goal axes** (e.g. a `forbidden_elements` axis with high weight; analyst's `detected_elements` deterministically scores the axis 1.0 when no forbidden present, scaled down per detection). Continuous signal, no hard gates — consistent with [ADR-0006](adr/0006-no-quality-threshold-hard-gates.md). The adapter checks `policy.objective.primary_metric` at `scaffold_check()` time against the declared Goal axes; misnamed axes fail fast.

### Proposer-check schema

The **Proposer check** has two layers (per [ADR-0004](adr/0004-proposer-check-mechanical-precheck-and-critic-layer.md)):

- **Proposer precheck** (`adapter.proposer_precheck`) — deterministic. Builds comfy-opt-internal `ComfyObjection`s (closed `rule` enum, `target`, `evidence_refs`) and **down-projects** them to optimus's wire `ProposerCheckObjection = {severity: Literal["high","medium","low"], message: str}` (the wire type lives in optimus's `clo/models/abandon_envelope.py`; comfy-opt imports it). Severity does **not** gate — see routing below.
- **Proposer critic** — one LLM call. Reads the diff, the precheck objections, the freeze list, the proposer's commit message, and the comfy-opt-native workflow inspection (`comfy_workflow_inspector`) plus the **ComfyUI graph-shape check** output. The graph-shape check parses the *assembled* workflow with `{{name}}` handles substituted to trusted values; the critic runs on the local/trusted tier (ADR-0013), so it receives the substituted workflow directly — no dummy substitution, no second scrubber on the result. Emits **free prose** — bullet-listed objections appended to the mechanical findings. No structured-output retry, no own burnout reason — its retry budget is the patch_proposer Role's loop budget per ADR-0011. A transient call failure on the critic surfaces as prose feedback ("the check could not be completed due to <error>; consider whether the change is unusually large") rather than a chain-halt — the iteration proceeds with mechanical-only feedback.

The check's remit is **legality only** — user-declared constraints (freeze list, pinned inputs) plus ComfyUI structural requirements (graph validates, models exist, values are in-range). Quality of the change is the **proposer's** responsibility (its model + prompt + tools must produce sensible changes); whether the change advances the planner's hypothesis is a separate question best handled by a future alignment agent (noted as future work in agent-design.md).

```python
# comfy-opt-internal — never crosses the optimus seam
class ComfyObjection(BaseModel):
    severity: Literal["high", "medium", "low"]     # presentation only (ordering/emphasis) — does NOT gate
    rule: Literal[
        # Mechanical pre-check (adapter.proposer_precheck)
        "frozen_key_touched",                      # policy.tuning.frozen or goal.pinned_inputs
        "freeze_list_drift",                       # surface yaml mutates a frozen key
        "node_id_renumbered",                      # ADR-0009 invariant
        "surface_template_inconsistency",          # comfy-opt format invariant: surface entry without
                                                   #   matching template node, or vice versa
    ]
    target: str                                    # "surfaces/sampler.yaml#3.cfg" or "template.json#node:5"
    message: str
    evidence_refs: list[str]                       # diff line numbers, /object_info paths, etc.

# at proposer_precheck return, each ComfyObjection → optimus's wire type:
#   ProposerCheckObjection(severity=o.severity, message=render(o.rule, o.target, o.evidence_refs))
```

Note: the `rule` enum lists only mechanical rules and is **internal** to comfy-opt (`ComfyObjection`), not on the wire. Findings the **Proposer critic** typically calls out — `broken_connection`, `missing_model`, `illegal_value` — are emitted as **prose**, not enum values. The mechanical floor is categorical for *message construction*; the critic's contribution is descriptive.

Routing (per ADR-0016 — optimus has **no severity-tiered gating**; the gate is binary):
- **Any** non-empty objection list ⇒ optimus flattens it to feedback strings and the proposer retries with the objection messages + critic prose appended as **Feedback**. `proposer_check_retry_cap` exhausted ⇒ **Burnout** (`proposer_check_burnout`).
- Empty list ⇒ the precheck passes and the check proceeds to the **Proposer critic**.
- `severity` is carried only for message ordering/emphasis (render high-severity loudest); optimus ignores it. There is no `high` blocks / `medium` advises / `low` logs behavior — that mechanism does not exist in the framework.

The check does **not** read goal axis weights or analyst output — it judges legality, not strategic value or quality. Repeated-seed-clamp signals live in the runner's `seed_clamp_warning` artifact and the planner reads them across history (see §`runner_script`); the proposer check pre-runs and has no history to pattern-match against. The critic's prose surface is its own escape valve — there is no out-of-band escape enum on the mechanical objection schema.

### Agent-evaluator output schemas

**The agent evaluators' wire output is optimus's, not comfy-opt's** (ADR-0016). The success_evaluator emits the frozen `SuccessAnalysis`; the failure_evaluator emits the frozen `FailureAnalysis`. comfy-opt does **not** define a commit-envelope shape — optimus owns the loop that routes/scores/commits, so it owns these schemas:

```python
# optimus-owned (clo/models/agents.py) — comfy-opt imports, does not redefine
class SuccessAnalysis(BaseModel):
    lesson: str
    success_summary: str

class FailureAnalysis(BaseModel):
    diagnosis: str
    repair_target: Literal["repair", "revise"]     # THE control-flow field comfy-opt depends on
    repair_direction: str | None = None            # populated iff repair_target == "repair"
    revise_direction: str | None = None            # populated iff repair_target == "revise"
```

The richer interpretation comfy-opt's prompts elicit — axis summaries, strengths/weaknesses, preservation candidates, an honest `win_worth_keeping`, `hypothesis_tested`, the failure-class and responsibility categories, `confidence` — is **not typed wire output**. The discriminating test (ADR-0016): a field is a wire field only if optimus must route/score/commit on it. `repair_target` passes; nothing else does (`derive_best_experiment` selects on `aggregate_metrics` + `outcome`, both framework-owned). So the richness lives in two off-wire homes:

- **Prompt-shaped prose.** The taxonomies (agent-design.md) shape what the agent writes into `lesson` / `success_summary` / `diagnosis`. A human reads the category in the prose; no consumer parses it.
- **`EvaluationResult.details` / `output_dir`.** Anything the *next planner* must re-read — `replica_instability`, `seed_strategy`, `comfy_run_metadata`, the `hypothesis_tested` judgment, axis deltas — is written by `evaluate()` to `EvaluationResult.details` (within-iteration) and/or to `output_dir` artifacts (chain-stable, survives worktree teardown). comfy-opt's planner `context_provider` re-renders them into the planner prompt; optimus carries `details` but only renders `per_field`/`per_case` itself.

There is **no adapter-controlled commit-envelope block.** Optimus's success commit body is framework-built (subject, Hypothesis, Change = `rationale`, Result = metric pairs, Lesson = `success_analysis.lesson`, trailers, and a framework-owned `clo-metrics` fence). Optimus reserves an adapter-private `clo-envelope` fence as a v1-tolerated, unparsed extension, but **comfy-opt v1 does not use it** — its cross-iteration structured state rides `output_dir` (chain-stable) and `EvaluationResult.details`, not the commit.

**Output transform invariant.** The transform (sidecar-derived; see US #25 / ADR-0007) may rewrite only the prose strings on an adapter-owned allowlist (`SuccessAnalysis → {lesson, success_summary}`, `FailureAnalysis → {diagnosis}`); the defensive merge in `output_transform.py` sources every other field — including the control-flow `repair_target`, `repair_direction`, `revise_direction` — from the original, so the scrubber can never corrupt the routing decision. The optimus schemas are plain strings, so the allowlist is adapter-owned and fails safe rather than relying on schema annotations.

**Malformed-output handling.** Schema-retry exhaustion on either evaluator abandons the iteration (`success_evaluator_malformed` / `failure_evaluator_malformed`); these are optimus's closed abandon reasons. The `repair`/`revise` direction-vs-target consistency is shaped by the prompt, not a comfy-opt model_validator (the schema is optimus's).

### Interface shapes (sketch)

```python
class ComfyOptPlatformAdapter(BasePlatformAdapter):
    platform_config_schema: type[BaseModel] = ComfyPlatformConfig
    platform_policy_schema: type[BaseModel] = ComfyPlatformPolicy

    def prompt_fragment(self, role: AgentRole) -> str: ...
    def context_provider(self, role: AgentRole, ctx, msg) -> ContextProviderContent: ...
    def role_runner(self, role: AgentRole) -> RoleRunner: ...
    def scaffold_check(self, plugin_dir, manifest) -> list[ValidationError]: ...   # optimus ValidationError {path, message, category}
    def run(self, plugin_dir, manifest, config) -> RunnerOutput: ...               # SYNC; blocks optimus's executor thread (ADR-0015)
    def has_comparable_output(self, output: RunnerOutput) -> bool: ...
    def describe_runner_output(self, output: RunnerOutput) -> str: ...             # REQUIRED override — renders comfy_error for the failure_evaluator prompt
    def evaluate(self, output: RunnerOutput, plugin_dir, manifest) -> EvaluationResult: ...
    def proposer_precheck(self, diff_text, ctx) -> list[ProposerCheckObjection]: ...   # {severity, message}; severity does not gate
    def proposer_check(self, diff_text, ctx, plan, prior_failed_attempts: int) -> str | None: ...   # prior is a retry COUNT, not prose
    def post_process(self, role: AgentRole, ctx, agent_output) -> BaseModel: ...

# Non-trusted partition — the only half passed to frontier roles (planner, proposer).
# Confidential fields (prompt, descriptions, notes, style_targets) live in TrustedGoal.
class Goal(BaseModel):
    goal_id: str
    task_type: Literal["text_to_image", "text_to_video"]
    axes: list[GoalAxis]                             # name + weight; descriptions are trusted (see TrustedGoal)
    pinned_inputs: dict[str, dict[str, Any]] = {}    # node_id → {key: value}; trusted-flagged values route to the sidecar
    extra_context: dict[str, object] = {}            # preserved unknown top-level keys; NON-TRUSTED (story 10)

class ImageGoal(Goal):
    task_type: Literal["text_to_image"]
    # structural-only fields; element *descriptions* are trusted

class VideoGoal(Goal):
    task_type: Literal["text_to_video"]
    video_targets: VideoTargets

# Trusted partition — loaded from goal.trusted.yaml, never reaches frontier roles (ADR-0013).
class TrustedGoal(BaseModel):
    prompt: str
    negative_prompt: str | None = None
    axis_descriptions: dict[str, str] = {}           # keyed by Goal axis name
    required_elements: list[str] = []
    optional_elements: list[str] = []
    forbidden_elements: list[str] = []
    style_targets: list[str] = []
    notes: str | None = None
    trusted_variables: dict[str, str] = {}           # {{name}} → value
    pinned_input_values: dict[str, Any] = {}         # "<node>.<input>" → value

class ComfyPlatformConfig(BaseModel):                # validates manifest.platform_config
    comfyui_url: str
    evaluator: EvaluatorConfig
    endpoints: list[EndpointConfig]                  # per ADR-0013; named endpoints
    role_endpoints: dict[str, str]                   # role name → endpoint name; tier is implied by assignment (planner/proposer = frontier, rest = local). Covers primary roles + adapter-internal call sites (visual_analyst, proposer_critic, output_transform)

class ComfyPlatformPolicy(BaseModel):                # validates policy.platform_policy
    tuning: TuningPolicy
    evaluator: EvaluatorPolicyOverrides | None = None
    debug: DebugPolicy = DebugPolicy()

# manifest.platform_config.evaluator — stable implementation defaults + endpoint declarations.
class EvaluatorConfig(BaseModel):
    visual_analyst: Literal["contact_sheet_vlm", "vit"]
    visual_analyst_endpoint: str                     # endpoint name; resolves against the manifest's endpoint declarations
    output_transform: OutputTransformConfig | None = None    # scrubber endpoint/model; EXISTENCE is derived from goal.trusted.yaml, not this field (see below)
    seed_replicas: int = 4                           # default; policy may override per run
    chain_seed: int | None = None                    # default: derived from first commit hash
    segments: list[tuple[float, float]] | None = None    # default; segments are per-run policy (overridable below)
    replica_instability_bimodality_threshold: float = 0.3   # default; story 19b

# policy.platform_policy.evaluator — per-run overrides only. The loader merges policy over config.
class EvaluatorPolicyOverrides(BaseModel):
    segments: list[tuple[float, float]] | None = None
    seed_replicas: int | None = None
    visual_analyst_endpoint: str | None = None       # retarget without editing the manifest
    replica_instability_bimodality_threshold: float | None = None

class OutputTransformConfig(BaseModel):
    # No `enabled` flag and no user mandate file. The scrubber runs iff goal.trusted.yaml
    # declares trusted content. The prompt composes through skills.yaml like the
    # other prompt-bearing entries; the sidecar-generated trusted-content skill
    # supplies redaction inputs. This config only picks WHERE the scrubber runs.
    endpoint: str                                    # endpoint name; resolves against the manifest's endpoint declarations
    model: str
    timeout_seconds: int = 30
    max_retries: int = 2

class EndpointConfig(BaseModel):
    name: str
    url: str                                         # OpenAI-compatible HTTP endpoint
    # No `accepts_trusted` flag — trust is structural (ADR-0013); tier is implied by which
    # role an endpoint is assigned to in `role_endpoints`.

class TuningPolicy(BaseModel):
    frozen: list[NodeKey] = []                       # NodeKey = "{node_id}.{input_name}"

class DebugPolicy(BaseModel):
    capture_role_calls: list[str] = []               # per ADR-0014; "*" = all roles, named entries = those only
```

Workflow-shape caps (`max_iterations`, `max_abandoned_iterations`, `repair_attempts_cap`, `proposer_check_retry_cap`, `transient_retry_cap`) live in optimus-owned `policy.stop_conditions`, **not** in `platform_policy`. comfy-opt only reads them indirectly through optimus's run-loop behavior.

### User-editable layer vs. system core

The agent layer (per-role skills, mechanism-rule addenda, vendored domain markdown, the **Output transform** prompt) is the part of comfy-opt a user might reasonably want to tune. The adapter core (modules above, file layout, MCP wiring, schemas, the output-transform boundary mechanism and pass-through merge) is system code most users should never touch. The package layout makes that visible:

```
comfy_opt/
├── core/                   ← workflow primitives: ui<->api, decomposition, assembler, runner pieces,
│                             evaluator pipeline, schemas, scaffold_check, proposer_precheck,
│                             MCP client wrapping. Lives without optimus; the optimus adapter is
│                             the first consumer.
├── adapter.py              ← optimus PlatformAdapter; thin wiring over core/
└── skills/                 ← user-interest layer; surfaced separately for editing/override
    ├── roles/<role>/       ← one dir per primary role (4 dirs: patch_proposer / success_evaluator / failure_evaluator / experiment_planner)
    │   ├── system-preamble.md      ← role mandate, schema, files-read; non-overridable
    │   └── system-postamble.md     ← role mandate restated, output spec; non-overridable
    ├── system/                     ← mechanism-rule addenda loaded as system defaults
    │   ├── output-transform-contract.md
    │   ├── freeze-list-contract.md
    │   ├── observation-space-discipline.md
    │   ├── no-quality-gates.md
    │   └── structural-mutation-discipline.md     ← proposer-only; "prefer surface edits before structural changes; use structural changes when surface tweaks of relevant axes have stalled"
    └── domain/                     ← vendored ComfyUI knowledge (named skills)
        ├── comfyui-core.md
        ├── troubleshooting.md
        ├── model-compatibility.md
        └── families/               ← per-model-family skills: wan-t2v-video, flux-txt2img, qwen-*, etc.
```

There is no `family_patterns/` and no auto-detection registry: `comfy-opt import` does not guess. Setup is agent-assisted via the **Setup brief** (`AGENTS.md`) the import command writes — see story 7a.

User-editable layers live outside the package: an optional **global** `~/.config/comfy-opt/skills.yaml`, a **workflow** `<workflow>/clo/skills.yaml` scaffolded by `comfy-opt import`, and an **experiment** `<workflow>/clo/skills.yaml` on the experiment branch (same path, branch-scoped via git). Each layer specifies per-role `include:` and `exclude:` lists referencing skill files by package ID (`comfy-opt/<path>`) or relative path. System bracketing files (`system-preamble.md` / `system-postamble.md`) are not in any layer and cannot be excluded.

Two kinds of inclusion, discriminated by frontmatter: a file with a `name:` frontmatter is a **named skill** (rendered in a "Skills available to you" section, listable, discoverable to the agent); a file without frontmatter is a **prompt addendum** (spliced as inline text, not announced to the agent as an option). System mechanism rules ride as addenda — operating constraints, not menu items.

`comfy-opt skills show <role>` and run-start logs render the composed prompt with provenance per entry. The composition algorithm, layering rules, scaffolding behavior, and inspection contract are specified in [agent-design.md § Skill composition](agent-design.md#skill-composition); domain markdown is vendored from artokun's skills tree under attribution per [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md).

### Storage layout

```
my-experiment/
├── .git/                   ← optimus-managed
├── .gitignore              ← written by `comfy-opt import`; ignores goal.trusted.yaml and output/
├── AGENTS.md               ← Setup brief written by `comfy-opt import` (story 7a)
├── goal.yaml
├── goal.trusted.yaml       ← trusted sidecar (ADR-0013); .gitignored, never in chain history
├── source.json             ← preserved UI workflow
├── template.json           ← API-format graph; mutable by proposer (structure + values). Surfaces override values; structural mutations land here.
├── surfaces/
│   ├── prompts.yaml
│   ├── sampler.yaml
│   ├── model.yaml
│   └── misc.yaml
├── input/                  ← reference images, conditioning inputs
├── output/
│   └── <run-id>/
│       └── <iteration-id>/
│           ├── replica-0/  ← raw ComfyUI outputs per seed replica
│           ├── replica-1/
│           ├── frames/     ← sampled frames + contact sheets
│           ├── runner_output.json
│           ├── metrics.json
│           ├── media_analysis.json
│           ├── evaluation_result.json   ← what evaluator.py emitted (untransformed). Consumed by success_evaluator; the commit envelope carries the post-Output-transform success_evaluator output, not this file.
│           ├── output_transform.json    ← per-call audit record (only when transform configured)
│           ├── trust_audit.jsonl        ← per-iteration trust audit log (ADR-0013), one line per LLM call this iteration
│           └── role_calls/              ← debug capture (ADR-0014), one file per LLM call when the role is enabled in policy
├── workflows/              ← assembled API workflows (transient)
└── clo/
    ├── manifest.json       ← optimus manifest with platform: comfy-opt + endpoint declarations
    ├── policy.yaml         ← optimus policy with platform_policy.tuning + platform_policy.debug
    ├── runner.py           ← plugin runner script
    ├── evaluator.py        ← plugin evaluator script
    ├── skills.yaml         ← per-role skill include/exclude (workflow on trunk; experiment on branches)
    └── skills/             ← optional user-authored skill files referenced by skills.yaml
```

Three storage tiers with distinct trust and lifecycle characteristics:

- **Per-iteration artifacts and traces** (`output/<run-id>/<iter-id>/`): frames, contact sheets, ComfyUI output media, raw VLM responses, `runner_output.json` snapshot, output-transform audit records, trust audit log, debug captures (when enabled). This path is plugin-rooted, comfy-opt-configured, **outside** the per-iteration worktree (worktrees are torn down each iteration), and **outside** optimus's `trace_dir`. `comfy-opt import` `.gitignore`s `output/`, so it is on the user's disk only — never transmitted, never committed; the trust audit log and debug captures (which may hold resolved trusted content) therefore never enter chain history. Confidentiality is local-machine; whether a leakage boundary applies to this directory depends on whether the user configured an Output transform and what its mandate is.
- **Optimus traces** (`trace_dir`): owned by optimus, comfy-opt does not write here and does not depend on its lifecycle.
- **Git commit envelope**: only the **post-Output-transform agent-evaluator output** (the post-`post_process` success_evaluator commit envelope on the success path, or the post-`post_process` failure_evaluator analysis on the revise/abandoned paths) plus the numeric `aggregate_metrics` it summarized. When the Output transform is unconfigured the envelope carries the raw agent output. Durable, potentially shared chain history. The invariant is "commits carry insights, not logs" — the untransformed `EvaluationResult`, raw `RunnerOutput`, stdout/stderr, and pre-transform agent outputs never reach the envelope.

The plugin evaluator runs per-iteration on the *current* `RunnerOutput` only; cross-iteration access happens at well-defined seams (the commit envelope, read by planner and agent-evaluators; the `comfy_eval_artifacts` skill, which lets agents opt in to browsing prior iterations' on-disk artifacts). The pipeline does not reach into history on its own.

`ExecutionConfig.output_dir` is plugin-rooted and chain-stable. comfy-opt does not require `trace_dir` to be chain-stable — its worktree-scoping is fine.

### Export auto-layout

Export builds a fresh UI workflow from the winning API state. `source.json` is consulted for *layout hints* on nodes whose IDs survived the optimization (preserving the user's mental map of what's where), but is not used as a structural template. New nodes — added by the proposer during structural mutations — are placed by a minimal layout algorithm.

The minimum bar: avoid overlap, keep flow roughly left-to-right where the API graph admits a topological ordering, fit within a sane bounding box. The exact algorithm (grid placement in unoccupied regions of the source layout? full re-layout via dagre/cola? something else?) is left open as an implementation question — the choice doesn't gate any other decision and can be tuned post-MVP without protocol changes.

### User install / deployment

```
1. pip install comfy-opt              # ships adapter, role prompts, skills, evaluator pipeline
2. configure MCP client to launch:    # comfy-opt's MCP integration uses this server
       npx comfyui-mcp                # artokun's npm package, MIT
3. (already running) ComfyUI          # at the URL configured in manifest.platform_config
```

No second source-clone, no submodule, no build step beyond what `pip` does. The npm package is launched on-demand by the MCP client (or pre-installed via `npm i -g comfyui-mcp`).

### Hard requirements

- Live ComfyUI at the URL configured in `manifest.platform_config.comfyui_url`. comfy-opt fails fast if unreachable at run start; per-iteration unreachability makes `has_comparable_output` return `False` and routes the iteration to the failure evaluator.
- The artokun `comfyui-mcp` server reachable via the configured MCP client (default: `npx comfyui-mcp`). See [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md).
- A locally-hosted vision model endpoint for the MVP `ContactSheetVLMAnalyst`. Configured in `manifest.platform_config.evaluator.visual_analyst_endpoint`.
- A working optimus install providing: `PlatformAdapter` Protocol with declared schemas; the four LLM-driven primary roles; restructured workflow with `result_router` + split evaluators + the proposer's check stage; the two-script plugin contract owned by `CLISubprocessAdapter` (separate from comfy-opt); `RunnerOutput` model; `has_comparable_output`; `CLO-Outcome` trailer + marker commits; the diff-time hooks (`scaffold_check`, `proposer_precheck`, `proposer_check`); `RepairContextProvider` wiring; typed `TransientCallError` / `StructuredOutputError`; `IterationContext` carrying `prior_terminal: IterationTerminal | None`; the abandoned-envelope shape; the `typed_call` primitive for adapter-internal LLM calls; and the **adapter-boundary split** (`BasePlatformAdapter` + `CLISubprocessAdapter` + `clo.platforms` entry-point registry).

## Testing Decisions

Tests target external behavior of each module. Following optimus's pattern (mock at the LLM client boundary; never make real LLM calls in CI).

### Unit-tested deterministic core

These are pure or near-pure modules, ideal for fixture-driven unit tests:

- **`goal_schema`** — discriminator dispatch (`text_to_image` → `ImageGoal`, `text_to_video` → `VideoGoal`); axes-weight normalization (raw `weight: 3, 1` → normalized `0.75, 0.25`); axis-name uniqueness rejection; empty `axes` rejection; top-level `extra` passthrough; nested `extra="forbid"` rejection.
- **`workflow_format`** — round-trip a fixture UI workflow through `ui_to_api` then `api_to_ui` (with no overrides) yields the original; widget-array ordering preserved; link reconstruction correct.
- **`decomposition`** — connections never appear as surface keys; every value-shaped input does; one-node-one-file invariant; deterministic grouping for known node types; `misc.yaml` fallback for unknown types.
- **`assembler`** — surface overrides merge correctly; frozen keys not in override dict are not touched; goal-pinned inputs override policy-allowed surface values; assembled workflow is structurally equal to template when surfaces are empty.
- **`tuning_policy`** — precedence chain (goal pin > policy freeze > tunable); `is_tunable` queries; coverage of edge cases.
- **`objective_metrics`** — fixture image/video → known-good metric ranges.

### Integration-tested I/O modules

- **`comfy_client`** — against a fake ComfyUI HTTP fixture (recorded responses for `/prompt`, `/object_info`, `/history/<id>`, output retrieval). Cover: success path, graph-rejection, runtime error, unreachable / timeout.
- **`runner_script`** + **`adapter.has_comparable_output`** — end-to-end against a fake ComfyClient. Cover: ComfyUI accepted + completed + decoded → `True`; rejected → `False`; runtime-error → `False`; missing-output → `False`; undecodable-output → `False`.
- **`evaluator_pipeline`** — end-to-end on a `RunnerOutput` fixture with a stub `MediaCritic` returning fixed `MediaAnalysisResult`. Cover: image flow (no segments), video flow (segmented).
- **`output_transform`** — invocation tested at the LLM-client mock boundary. Cover: (a) sidecar present, scrubber edits prose strings → `repair_target` / `repair_direction` / `revise_direction` round-trip unchanged regardless of what the mocked call returned (the defensive merge is the load-bearing test), (b) no sidecar / no trusted content → identity, (c) malformed output past retries → `TransientCallError` → chain **Halt** (not abandon), (d) trust-audit record written with correct `scrubbed`/`edited_fields` list. The shipped scrubber template's rendering from a sample sidecar is asserted; output *content* quality is smoke-tested, not unit-asserted.

### Smoke tests

- **`adapter`** — exercise via the optimus integration on a tiny fixture experiment target. Assert one full iteration completes end-to-end against fakes (fake ComfyClient, fake MediaCritic, mocked optimus LLM client). Cover both branches of `has_comparable_output`.
- **`cli`** — Typer's CliRunner covers `import` / `decompose` / `export` against fixture workflows.

### Skipped for MVP

- `agent_prompts` content and `comfy_opt/skills/` markdown — prose, not algorithmic. The composition machinery (system + default + addenda merging) gets a unit test asserting `_system.md` appears verbatim regardless of user overrides; everything else is validated through the smoke test and design iteration in [agent-design.md](agent-design.md).
- `frame_sampler` — relies on ffmpeg; covered by `evaluator_pipeline` integration test.

### Test architecture notes

Tests must respect the boundary that `goal_schema`, `workflow_format`, `decomposition`, `assembler`, `tuning_policy`, `objective_metrics` are **pure** — no ComfyUI dependency, no LLM dependency, no filesystem assumption beyond reading fixture files.

Tests must mock at the optimus LLM client boundary per optimus's ADR-0003. The MVP `ContactSheetVLMAnalyst` calls a local vision model directly — its tests should mock the vision-model HTTP client at the same level.

## Out of Scope

- **Re-decomposition mid-chain.** `comfy-opt decompose` works as a one-shot; running it on an experiment with chain history is allowed but produces undefined behavior for the existing chain.
- **Cross-chain orchestration / population search.** Per [ADR-0001](adr/0001-linear-chain-not-population.md), comfy-opt drives one linear chain.
- **Pairwise tournament judging.** The MVP scores absolute, not pairwise.
- **Advanced motion / temporal metrics.** Optical-flow magnitude, frame-embedding LPIPS — deferred. MVP video metrics: frame-difference flicker proxy + VLM judgment.
- **Model-compatibility solver.** The proposer relies on the proposer-check (and its prompts) to avoid bad model+sampler combos. No automatic compatibility check beyond ComfyUI's graph validation.
- **Cost tracking and budgeting.** Out of scope for comfy-opt — neither LLM token cost nor evaluator GPU time is tracked or budgeted.
- **VLM choice abstraction beyond `MediaCritic`.** MVP ships `ContactSheetVLMAnalyst`; the protocol exists for future `ViTAnalyst` but no second implementation in MVP.
- **Quality threshold gates.** No "minimum semantic alignment" or similar hard gates; low-fitness results commit as `success`. See [ADR-0006](adr/0006-no-quality-threshold-hard-gates.md).

## Open Items

Tracked for resolution during implementation; none gate the architecture above.

### Implementation details

- **Attach-mode log-capture shim.** Optimus issue #13 finalized `RunnerOutput.stdout/stderr` as `str | None`. Subprocess-launched mode captures directly and returns strings; attach-mode (user-launched ComfyUI) returns `None` until a small HTTP shim or process-attach strategy is built. `None` is a valid steady state; the failure_evaluator must handle it without confusing it with `""`.
- **License verification for vendored skills.** Confirm the artokun skills directory's license (the npm package is MIT) before vendoring any markdown into `comfy_opt/skills/domain/`.
- **Seed detection robustness.** The runner's MVP heuristic (INT-typed inputs whose key name matches `seed | noise_seed | rand_seed`) covers stock ComfyUI nodes but misses custom-node naming variants (`seed_number`, `noise_seed_1`, `control_seed`, etc.). The path forward is to consult `/object_info` input metadata at decomposition or runner time and infer seed semantics from input-type annotations rather than key names. Decide the heuristic + fallback order during runner implementation; until then, custom-node seed inputs that miss the regex stay un-clamped (silently random per replica), which is a *recoverable* miss — the failure mode is "less seed control than we wanted," not an invariant break — but worth fixing before custom-node-heavy workflows are first-class.
- **ComfyUI cache-determinism.** Empirical check that our assembler produces byte-identical node JSON for unchanged surfaces across iterations, so ComfyUI's node-input-keyed execution cache reuses model loaders / VAE encode-decode across iterations. Risk: every iteration is a cold start if the assembler is sloppy with key ordering or float repr.
- **ComfyUI graph-shape check (artokun `validate_workflow`) version drift.** Artokun's MCP tool was last audited against ComfyUI 0.3.x–0.4.x. Confirm it matches the user's actual ComfyUI version, or have a fallback strategy (defer to actual submission and let ComfyUI reject).
- **Export auto-layout algorithm.** Minimum-overlap grid placement vs. full re-layout via a graph-layout library — left open per Implementation Decisions § "Export auto-layout."
- **`cancel_current` / `clear_queue` semantics.** When does the runner need them? On timeout? On abandon? Flag for runner-implementation.
- **Video output retrieval through ComfyUI.** Stock ComfyUI writes video outputs to its `output/` directory; we read from disk. Confirm the disk layout for video formats matches our `output/<run-id>/<iter-id>/` mapping.
- **Setup brief (`AGENTS.md`) authoring.** The brief written by `comfy-opt import` needs concrete content: how to inspect `template.json`, how to recognize a model family, how to choose `comfy-opt/domain/families/<x>` skills, how to draft `goal.yaml` axes for a given task type, how to populate `clo/skills.yaml`. Audience is an LLM agent acting as CLI proxy (or a careful user). No fallback, no half-baked guessing — see ADR-0010 / agent-design § Skill composition.

### User ergonomics (deferred, surfaced but not designed)

- **Long-run UX.** `optimize` runs for hours. Live progress shape (JSON-lines log? pretty TUI? "tail this commit ID"?), terminal detach/reattach (tmux convention vs. built-in), Ctrl-C semantics (commit-on-abort with `CLO-Outcome: abandoned`?). No decision yet.
- **Goal-mid-chain semantics.** What happens if the user edits `goal.yaml` after iterations have committed: chain extends with stale prior history, planner resets, or branch-the-chain workflow? Affects how the planner ingests `prior_terminal` and renders chain history.
- **Export winner selection.** Default rule: max `primary_metric` among `outcome == "success"` commits (matches optimus's `derive_best_experiment`). Override flag `comfy-opt export <experiment> --iteration <iter-id>` for "I liked iteration 7 better" — needs CLI design.
- **LLM credentials placement.** Where does the user put `ANTHROPIC_API_KEY` / equivalent? Env var, `policy.yaml`, `.env` in the experiment? Optimus's territory but install story should answer it.
- **Recommended VLM endpoint default (MVP-blocking).** `ContactSheetVLMAnalyst` requires a vision-capable LLM endpoint; we have no recommended default. This blocks a turnkey install story — without a recommended path the user faces a "go set up a VLM yourself" detour before the first run. Candidates we owe an MVP-time decision on: **Ollama** (`ollama pull llava` or `qwen2-vl`, OpenAI-compatible HTTP at `:11434`) — easiest to set up, most established local-model audience, model quality acceptable for contact-sheet judgment but not state-of-the-art on small details; **LM Studio** (OpenAI-compatible, GUI-driven model management) — friendlier for users who already use it, narrower install audience; **a hosted provider via the user's existing API key** — best model quality, identity-default Output transform may not be acceptable trust posture for users who configured a hosted endpoint there too. Default to recommend Ollama with a named vision model, ship the install story with concrete `ollama pull <name>` + endpoint config, and document the hosted-provider trust trade-off so users opting in choose it deliberately. Pick the specific model name as part of the install-story authoring task.
- **Multi-experiment / shared ComfyUI queue.** Two `comfy-opt optimize` runs on different experiments share one ComfyUI server's queue; if it's also the user's desktop ComfyUI, jobs collide. The `RunnerOutput.artifacts["comfy_run_metadata"]` forensic surface (see § `runner_script`) records the data needed to detect collisions post-hoc; what's still undesigned is the *response* — collision warning at run start, optional managed-instance mode that spawns a dedicated ComfyUI per chain, sequential-mode lock on the shared queue, etc. Defer the response design until a real workflow surfaces what's actually painful.

## Further Notes

- Agent-role *content* — prompt addenda, mutation taxonomies, failure-pattern catalogs, skill files — is designed in the companion [agent-design.md](agent-design.md). This PRD owns the contract surfaces; that doc owns what flows through them.
- The ADRs in `docs/adr/` cover the load-bearing decisions. Read them alongside this PRD.
- Node-ID stability under structural mutation is governed by [ADR-0009](adr/0009-node-id-stability-proposer-discipline.md): surviving nodes keep their original IDs, new nodes get fresh non-colliding IDs, removed nodes drop their surface entries. The proposer-check's mechanical layer verifies no surviving node was renumbered.
- The user-editable agent layer (per-role skill composition with layered `skills.yaml` + system bracketing) is governed by [ADR-0010](adr/0010-skill-composition-layered-yaml.md). Mechanism specified in [agent-design.md § Skill composition](agent-design.md#skill-composition).
- The `CONTEXT.md` glossary uses canonical terms throughout this PRD. When implementing, prefer those terms over synonyms — particularly: **plugin evaluator** (the `evaluator.py` script) vs **agent evaluator** (the LLM `success_evaluator` / `failure_evaluator` roles); **`has_comparable_output`** for the comparable/non-comparable signal; **outcome** (`success | revise | abandoned`); **trusted** (a content-flow partition — sidecar + references + endpoint-tier split, not a propagated boolean — per ADR-0013).
