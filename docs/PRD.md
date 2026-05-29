# PRD: comfy-opt — ComfyUI Platform Adapter for optimus

> **Targets the merged optimus revision** (`adapter-refactor` branch, `../optimus/docs/revision.PRD.md`). The `PlatformAdapter` protocol, six agent roles, two-script plugin contract (`runner.py` + `evaluator.py`), `has_comparable_output` router, `CLO-Outcome` trailer, marker commits on abandon, and removal of `passed` / `policy.constraints` are landed. Two follow-on optimus issues remain open and gate specific stories below: token-usage capture into `CostTracker` (story 35) and `PlatformAdapter.precheck_diff` (story 30); see `docs/issues.md`.

> **Scope.** This document covers the adapter / platform glue: protocol conformance with optimus, schemas, file layout, modules, MCP integration, scrubber boundary placement. The *content* of the six agent roles — prompt addenda, mutation taxonomies, failure-pattern catalogs, skill files — lives in [`agent-design.md`](agent-design.md), iterated separately. Adapter contracts referenced from there are owned here.

## Problem Statement

A user has a ComfyUI workflow that produces an image or video they want to be better — sharper, more on-prompt, fewer artifacts, more on-brand. They have intuitions about what to tune (prompts, sampler settings, models, LoRAs), but iterating manually means open-ComfyUI → tweak a node → press queue → watch → judge → repeat for hours per dimension. There is no closed loop and no memory across attempts.

`optimus` provides the closed loop in the abstract — it knows how to run a chain of experiments backed by git commits — but it has no concept of ComfyUI. It cannot translate a structured visual-quality goal into mutations of a ComfyUI workflow, cannot evaluate generated media, and cannot diagnose ComfyUI-specific failure modes.

The user does not want to learn the optimus framework, write platform glue, or fork its prompts. They want to point a tool at their workflow file and a description of what "good" looks like, then come back later to a better version.

## Solution

**comfy-opt** is the ComfyUI **PlatformAdapter** for optimus. It accepts a UI-format workflow and a structured **Goal spec**, drives an optimus chain that mutates the workflow toward the goal, and exports the winning result back to UI format.

The user-facing flow:

```
1. comfy-opt import flow.json ./my-experiment        # convert UI → API + decompose into surfaces
2. <write goal.yaml in ./my-experiment>              # describe desired output
3. <optionally edit policy.yaml's tuning section>    # freeze parameters you don't want touched
4. comfy-opt optimize ./my-experiment                # run the optimus chain
5. comfy-opt export ./my-experiment ./flow_optim.json   # convert winning result → UI
```

Behind the surface:

- **Decomposition** is mechanical and acts as an *onramp*: every non-connection input on every node is extracted into a per-node entry in a yaml file under `surfaces/`, so the proposer's first-line edits land in human-scannable yaml and `git diff` reads cleanly. The original workflow is preserved as `source.json`; the API-format graph is preserved as `template.json` and remains the proposer's canvas — it is mutable, the proposer may add/remove nodes and rewire connections when surface edits are insufficient. (See [ADR-0003](adr/0003-mechanical-decomposition-policy-driven-tunability.md).)
- **Tunability** is policy: every surfaced parameter is tunable by default. The user freezes anything they want untouched in `policy.yaml`'s `platform_policy.tuning` section. Goal-spec pins (e.g. fixed seeds) override policy.
- **The optimus chain** runs the restructured workflow per the optimus revision: `planner → proposer → validator → runner → result_router → (success_evaluator | failure_evaluator) → commit → memory_summarizer`. The router consults `adapter.has_comparable_output(runner_output)` to choose a path. (See [ADR-0005](adr/0005-split-evaluators-and-interpretive-failure-routing.md).)
- **The plugin ships two scripts** under `clo/`: `runner.py` (submits to ComfyUI, collects artifacts, emits `RunnerOutput`) and `evaluator.py` (runs the rest of the evaluator pipeline, emits `EvaluationResult`). The `evaluator.py` only runs on the success path; the failure path reads `RunnerOutput` directly.
- **The evaluator pipeline** is multi-stage and ends in a PII scrubber that sits at the trust boundary between local-only raw output and remote-callable prose. (See [ADR-0007](adr/0007-evaluator-as-multi-stage-pipeline.md).)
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

### Goal specification

(Field-level semantics — what `required_elements` etc. *mean* to the agents — are covered in [agent-design.md](agent-design.md). Stories here are about loading, validation, and pin-precedence mechanics.)

9. As a ComfyUI user, I want to specify priority weights as relative ratios that sum to anything, so that I do not have to do arithmetic to make them sum to 1.0.
10. As a ComfyUI user, I want unknown top-level keys in `goal.yaml` to pass through to the agents as raw context without breaking validation, so that I can leave free-form notes for the LLM agents to read.
11. As a ComfyUI user, I want to declare `task_type: text_to_video` (or `text_to_image`), so that the plugin evaluator runs the right metrics and the agent evaluators use the right prompts.
12. As a ComfyUI user, I want to pin a specific node's parameter (e.g. seed) in `goal.yaml`, and have that pin override any policy freeze and any proposer mutation, so that the optimizer never varies it.

### Tuning policy

13. As a ComfyUI user, I want every surfaced parameter tunable by default, so that I can press go without configuring anything.
14. As a ComfyUI user, I want to freeze specific node/key pairs in `policy.yaml`'s `platform_policy.tuning` section, so that I can lock parameters I do not want the optimizer to touch.
15. As a ComfyUI user, I want freezes at key granularity (e.g. "freeze `cfg` on node 3 but let `steps` change"), not just at file granularity, so that I can be precise about which knobs are off-limits.

### Optimization run

16. As a ComfyUI user, I want each iteration to run multiple seed replicas of the same surface configuration, so that I do not over-react to one unlucky random trial.
17. As a ComfyUI user, I want the plugin evaluator's per-replica scores aggregated by median (with std/range available in `details`), so that one bad seed does not torpedo a good configuration.
17a. As a ComfyUI user, I want the proposer to be allowed to **clamp a seed within a single iteration** (e.g. to isolate the effect of a CFG change), but not to develop a multi-iteration chain on a clamped seed — that is single-trial randomness laundering, not learning. The validator flags repeated clamped-seed iterations as a freeze-policy violation.
17b. As a ComfyUI user, I want the runner to report its **seed strategy** in `EvaluationResult.details` (e.g. `fixed_42_x4`, `random_x4`, `goal_pinned`), so that the success evaluator and planner can tell whether observed variance came from seed variation or VLM nondeterminism.
17c. As a ComfyUI user, I want the runner to **detect duplicate outputs** when clamped seeds (or otherwise deterministic settings) produce byte-identical artifacts across replicas, and score once instead of paying N times for the VLM, so that compute is not wasted on redundant evaluations.
18. As a ComfyUI user, I want a low-quality result to commit normally with `CLO-Outcome: success` and a low primary metric, so that the planner sees the negative evidence and can learn from it. (No quality threshold gates exist — see [ADR-0006](adr/0006-no-quality-threshold-hard-gates.md).)
19. As a ComfyUI user, I want runs that fail because ComfyUI errored, output is missing, or the evaluator pipeline broke to be routed to the failure evaluator (`has_comparable_output` returns `False`), which then either loops back to the proposer for repair (no commit) or commits with `CLO-Outcome: revise` based on its interpretive judgment.
20. As a ComfyUI user, I want intermediate generated artifacts saved under `output/<run-id>/<iter-id>/` per iteration, so that I can inspect them later to verify the optimizer's judgments. The commit envelope itself only carries the scrubbed `EvaluationResult`; heavy artifacts stay on disk.
21. As a ComfyUI user, I want the system to require a running ComfyUI instance and fail clearly if it is not reachable, so that I am not surprised by silent fallbacks.
22. As a ComfyUI user, I want repair-burnout and validator-burnout iterations to produce **marker commits** with `CLO-Outcome: abandoned` and a `CLO-Abandoned: <reason>` trailer, so that the chain history records why we stopped trying that direction.

### Evaluation

23. As a ComfyUI user, I want video segmented into user-configured `(start, length)` windows and scored per segment, so that I can see when in the video failures occur.
24. As a ComfyUI user, I want the `VisualAnalyst` stage inside `evaluator.py` to be replaceable behind the `MediaCritic` protocol, so that I can swap in a video-native ViT later without changing the rest of the pipeline.
25. As a security-conscious ComfyUI user, I want PII scrubbing applied to the **outputs** of both agent evaluators (success_evaluator and failure_evaluator) before their prose reaches the planner, proposer, memory_summarizer, or the durable git commit envelope. The evaluator agents themselves are trusted (configured against confidentiality-preserving endpoints) and may legitimately read raw `RunnerOutput` / `EvaluationResult`; the boundary is at their downstream-facing outputs, where quoted log content or sensitive prose could otherwise reach remote model APIs and chain history. Numeric metrics pass through unchanged.
26. As a ComfyUI user, I want the plugin evaluator's output-space critique fields (e.g. `improvement_pressure`) validated by a regex blocklist to reject workflow language (CFG, sampler, LoRA, etc.), so that the schema mechanically prevents the plugin evaluator from prescribing implementation fixes. (Prose-level "what should `improvement_pressure` *say* to be useful" lives in [agent-design.md](agent-design.md).)
27. As a ComfyUI user, I want objective metrics (blur, brightness, flicker) computed deterministically alongside the VLM critique, so that scoring is stable when the VLM is noisy.
28. As a ComfyUI user, I want the VLM endpoint, scrubber configuration, and segment policy all configurable in `manifest.platform_config` and `policy.yaml`, so that I do not have to fork comfy-opt to retarget the evaluator.

### Agent integration (mechanics only)

(Six-role *content* — prompt addenda, mutation taxonomies, failure-pattern catalog, skill files, summarization rules — is in [agent-design.md](agent-design.md). Stories here cover the contract surfaces the adapter provides.)

29. As a ComfyUI user, I want every LLM-driven role (proposer, validator, success_evaluator, failure_evaluator, planner, memory_summarizer) to receive a comfy-opt prompt addendum and a `ContextProvider` from the adapter, so that domain knowledge is injected without comfy-opt constructing agents itself.
30. As a ComfyUI user, I want the validator's diff inspection to be backed by a deterministic adapter-side pre-check (`git diff <parent>..HEAD` parsed against the freeze list and structural-mutation rules), so that mechanical violations are caught even if the adversarial agent misses them. Rules are sourced from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs (see [ADR-0004](adr/0004-validator-as-adversarial-agent.md)). **Depends on optimus's `PlatformAdapter.precheck_diff` hook** (open in `../optimus/docs/no-patch.PRD.md`); until that hook lands, freeze-list and structural-mutation enforcement degrades to LLM-only via the validator's `context_provider` rendering the rules as adversarial-agent prose.
31. As a ComfyUI user, I want every agent-evaluator output to flow through the adapter's `post_process` hook (where the PII scrubber lives), so that downstream consumers receive scrubbed prose without each agent having to opt in.

### Export and inspection

32. As a ComfyUI user, I want to export the winning iteration's API-format workflow back to UI format, so that I can open the optimized workflow in ComfyUI's web interface. Export *constructs a new UI workflow* from the winning API state — `source.json` is preserved as a reference for the user, not used as a layout target.
33. As a ComfyUI user, I want export to handle structurally-changed workflows (added/removed/rewired nodes) by laying out new nodes alongside preserved layout for surviving nodes, so that I do not have to manually rearrange the graph after the optimizer adds nodes.
34. As a ComfyUI user, I want to inspect the experiment chain at any iteration via optimus's existing `clo show` / `clo history` commands, so that I can see how the optimizer reasoned across the chain — including marker commits for abandoned iterations.

### Cost and budget

35. As a ComfyUI user, I want optimus's `CostTracker` to count tokens spent on the six LLM-driven roles (proposer, validator, success_evaluator, failure_evaluator, planner, memory_summarizer), so that `budget_exceeded_usd` triggers as expected. **Depends on optimus wiring `agent_framework` token usage into `CostTracker`** (currently unwired — `total_cost_usd` reports `$0.00`); see `docs/issues.md` A2.
36. As a ComfyUI user, I want documentation that local evaluator GPU time is not currently tracked or budgeted, so that I am not surprised when long video runs do not trigger budget stops.

## Implementation Decisions

### Modules

Deep modules organized for testability in isolation:

- **`goal_schema`** — Pydantic discriminated union on `task_type`. `Goal = ImageGoal | VideoGoal`. Strict on known fields; `extra="ignore"` at top level for forward-compat user notes; `extra="forbid"` on nested objects to catch typos. Loader normalizes `priority_weights` to sum to 1. Validates `improvement_pressure`-shaped fields against an output-space regex blocklist.
- **`workflow_format`** — UI ↔ API translation. `ui_to_api(ui_json) -> ApiWorkflow` for import; `api_to_ui(api, source_ui_hint=None) -> ui_json` for export, which **constructs a fresh UI workflow** from the winning API state. Where node IDs survived from the original (`source_ui_hint`), preserves their layout positions; new nodes are auto-placed (minimal grid layout — algorithm choice is an open implementation question). Encapsulates LiteGraph widget-array ordering and link reconstruction.
- **`decomposition`** — `decompose(api_workflow) -> dict[surface_filename, SurfaceFile]`. Mechanical link-vs-value rule. Aggressive surfacing. One-node-one-file invariant. Initial grouping heuristic (e.g. CLIPTextEncode → `prompts.yaml`, KSampler → `sampler.yaml`, *Loader → `model.yaml`); a fallback `misc.yaml` for unrecognized node types.
- **`assembler`** — `assemble(template, surfaces) -> ApiWorkflow`. Trivial deep-merge keyed by node ID. Template stays runnable standalone. Invoked inside `runner.py` immediately before submission.
- **`tuning_policy`** — `load_tuning(policy, goal) -> FrozenSet[NodeKey]`. Resolves the precedence chain (goal pin > policy freeze > tunable). Exports `is_tunable(node_id, key)` for the validator's context provider and the proposer.
- **`comfy_client`** — Wraps the **artokun `comfyui-mcp`** server (npm package, launched via `npx comfyui-mcp`; see [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md)). Calls go through MCP for: workflow submission (`enqueue_workflow`), structural validation (`validate_workflow`), node catalog (`get_node_info`), model listing (`list_local_models`), queue/job status, system stats. Stdout/stderr capture for `RunnerOutput.stdout`/`stderr` is a runner-side responsibility (no MCP tool covers it). The fields are typed `str | None` per optimus issue #13: `None` means "this comfy-opt deployment cannot capture logs" (e.g. attached to a user-launched ComfyUI without the shim wired) and is *distinct* from `""` ("captured, empty"). When comfy-opt launches its own ComfyUI it captures the subprocess directly and returns a string; until the attach-mode shim lands (open item below), attach-mode returns `None`. Retry/backoff for transient unreachability. Raises typed errors that `runner.py` records on `RunnerOutput`.
- **`runner_script`** (the plugin's `clo/runner.py`) — Assembles surfaces over the template, submits to ComfyUI via `comfy_client`, polls to completion, collects raw artifacts, and emits a `RunnerOutput` (output paths, ComfyUI response payloads, raw stdout/stderr, exit info). No interpretation, no scrubbing — `RunnerOutput` carries raw evidence the (trusted) evaluator agents need to read. Consumed by both `has_comparable_output` and the `evaluator_pipeline`. Writes heavy artifacts and a `runner_output.json` snapshot to `ExecutionConfig.output_dir` (the stable plugin-rooted path, **not** the per-iteration worktree).
- **`evaluator_script`** (the plugin's `clo/evaluator.py`) — Reads `RunnerOutput`, runs the evaluator pipeline (frame sampling → objective metrics → VisualAnalyst → cross-segment → aggregation → PII scrubber), assembles an `EvaluationResult` (`aggregate_metrics` + scrubbed `details`). Only invoked on the success path. Stage configuration from `manifest.platform_config.evaluator`.
- **`evaluator_pipeline`** — The library `evaluator.py` calls into. Orchestrates the six post-runner stages.
- **`visual_analyst`** — `MediaCritic` protocol; MVP implementation `ContactSheetVLMAnalyst` (4-frame contact sheets per segment, vision model call, structured-output enforcement with retry/repair). Future implementation `ViTAnalyst`. Returns the per-task discriminated `MediaAnalysisResult`.
- **`pii_scrubber`** — `scrub(agent_output) -> agent_output`. Invoked by the adapter at the agent-evaluator output boundary on both paths (success_evaluator commit-envelope output, failure_evaluator analysis output) before that prose reaches the planner / proposer / memory_summarizer / durable commit envelope. MVP implementation: regex-based on known-sensitive patterns (faces, embedded text, OCR captions). Configurable replacement strategy. Numeric metrics pass through unchanged. Not invoked inside `runner.py` or `evaluator.py` — the trust boundary is at agent-evaluator *output*, not input.
- **`frame_sampler`** — Video → frames per segment, contact sheet construction. ffmpeg + PIL.
- **`objective_metrics`** — Blur (Laplacian variance), brightness/contrast, frame-difference flicker proxy. Pure functions over loaded media.
- **`comfy_skills`** — The skill-and-tool surface available to the agent roles. Mechanical contract (here): per-role MCP-tool allowlists against the artokun server, plus a small set of comfy-opt-native read tools. The set of MCP tools is fixed by [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md):
  - **Per-role MCP allowlist** (read-only): proposer/validator/planner get `get_node_info`, `list_nodes`, `list_local_models`, `analyze_workflow`; validator additionally gets `validate_workflow`; agent evaluators and memory summarizer get none. Workflow-mutation MCP tools are never exposed.
  - **comfy-opt-native read tools** (mechanical): `comfy_workflow_inspector` (reads `template.json`, summarizes structure, maps nodes to surface files), `comfy_goal_reader` (typed reader of `goal.yaml`), `comfy_eval_artifacts` (reads frames, contact sheets, per-segment scores from prior iteration's `output/`).
  - The *prose-shaped* skill surface — vendored domain markdown re-curated per role under `comfy_opt/skills/` — is enumerated under § "User-editable layer vs. system core" below and designed in [agent-design.md](agent-design.md). Optimus's mechanical `patch_validator` skill survives the no-patch refactor (only the structured `Patch` *type* was removed) and continues to cover generic `validate_syntax` / `diff_summary` / `validate_surface_compliance`; comfy-opt's freeze-list and structural-mutation rules require an additional adapter-side check, sourced from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs (see story 30 and ADR-0004). The post-#12 `diff-reader` skill (`read_diff` / `list_changed_files`) is exposed to the validator role for the adversarial-agent layer.
- **`agent_prompts`** — `PromptFragment` and `ContextProvider` subclasses for the six roles, plus a `post_process(role, agent_output) -> agent_output` hook that the adapter installs (the success_evaluator and failure_evaluator hooks invoke `pii_scrubber`). The *content* of every prompt fragment is sourced from `comfy_opt/skills/roles/<role>/` and composed per § "User-editable layer vs. system core"; the module here is plumbing.
- **`adapter`** — `ComfyOptPlatformAdapter` implementing optimus's `PlatformAdapter` protocol. Declares `platform_config_schema` and `platform_policy_schema` as class attributes (validated by the optimus registry at load time). Wires every other module into the adapter contract. Optimus owns Agent construction; comfy-opt only contributes prompt fragments and `ContextProvider`s. Implements:
  - `validate(plugin_dir, manifest)` — requires a live ComfyUI per ADR-0002.
  - `run(plugin_dir, manifest, config) -> RunnerOutput` — invokes `clo/runner.py`.
  - `has_comparable_output(runner_output) -> bool` — `True` iff ComfyUI accepted the workflow, queue ran to completion, and all expected artifacts exist and decode cleanly.
  - `evaluate(runner_output, plugin_dir, manifest) -> EvaluationResult` — invokes `clo/evaluator.py`.
- **`cli`** — Thin Typer commands wrapping the modules: `import`, `decompose`, `optimize` (delegates to optimus with this adapter), `export`, `validate`.

### Interface shapes (sketch)

```python
class ComfyOptPlatformAdapter:
    platform_config_schema: type[BaseModel] = ComfyPlatformConfig
    platform_policy_schema: type[BaseModel] = ComfyPlatformPolicy

    def prompt_fragment(self, role: AgentRole) -> str: ...
    def context_provider(self, role: AgentRole, ctx, run) -> ContextProvider: ...
    def validate(self, plugin_dir, manifest) -> list[ValidationError]: ...
    def run(self, plugin_dir, manifest, config) -> RunnerOutput: ...
    def has_comparable_output(self, output: RunnerOutput) -> bool: ...
    def evaluate(self, output: RunnerOutput, plugin_dir, manifest) -> EvaluationResult: ...

class Goal(BaseModel):
    goal_id: str
    task_type: Literal["text_to_image", "text_to_video"]
    prompt: str

class ImageGoal(Goal):
    task_type: Literal["text_to_image"]
    negative_prompt: str | None = None
    required_elements: list[str] = []
    optional_elements: list[str] = []
    forbidden_elements: list[str] = []
    style_targets: list[str] = []
    priority_weights: dict[str, float] = {}
    pinned_inputs: dict[str, dict[str, Any]] = {}    # node_id → {key: value}

class VideoGoal(Goal):
    task_type: Literal["text_to_video"]
    # ... ImageGoal fields plus:
    video_targets: VideoTargets

class ComfyPlatformConfig(BaseModel):                # validates manifest.platform_config
    comfyui_url: str
    evaluator: EvaluatorConfig

class ComfyPlatformPolicy(BaseModel):                # validates policy.platform_policy
    tuning: TuningPolicy
    evaluator: EvaluatorPolicyOverrides | None = None

class EvaluatorConfig(BaseModel):
    visual_analyst: Literal["contact_sheet_vlm", "vit"]
    visual_analyst_endpoint: str
    pii_scrubber: PiiScrubberConfig
    seed_replicas: int = 4
    segments: list[tuple[float, float]] | None = None

class TuningPolicy(BaseModel):
    frozen: list[NodeKey] = []                       # NodeKey = "{node_id}.{input_name}"
```

Workflow-shape caps (`max_iterations`, `max_abandoned_iterations`, `repair_attempts_cap`, `validator_retry_cap`) live in optimus-owned `policy.stop_conditions`, **not** in `platform_policy`. comfy-opt only reads them indirectly through optimus's run-loop behavior.

### User-editable layer vs. system core

The agent-design layer (prompt fragments, role skills, vendored domain markdown) is the part of comfy-opt a user might reasonably want to tune. The adapter core (modules above, file layout, MCP wiring, schemas, scrubber boundary) is system code most users should never touch. The package layout makes that visible:

```
comfy_opt/
├── core/             ← adapter, runner, evaluator pipeline, schemas, MCP client wrapping
│                       Edit at your own risk; protocol with optimus depends on it.
└── skills/           ← user-interest layer; surfaced separately for editing/override
    ├── roles/<role>/
    │   ├── _system.md      ← non-negotiable: scrubber boundary, output-space rule,
    │   │                     freeze enforcement, the rules that keep the loop correct
    │   ├── default.md      ← shipped guidance; user-overridable
    │   └── (user addenda)  ← project-local additions, layered on top
    └── domain/             ← vendored ComfyUI knowledge, re-curated per role
        ├── comfyui-core.md
        ├── troubleshooting.md
        ├── model-compatibility.md
        └── families/           ← wan-t2v-video, flux-txt2img, qwen-*, etc.
```

The adapter's `agent_prompts` module composes a per-role prompt fragment from `_system.md` + `default.md` + user addenda + role-relevant `domain/` slices, in that order. `_system.md` is treated as load-bearing — its contents must appear in the composed prompt verbatim and cannot be silenced by user override.

The composition mechanism (file-suffix conventions for user addenda, project-local override directories, frontmatter merge rules, deployment ergonomics) is **deferred to [agent-design.md](agent-design.md)** and will firm up as we iron out the deployment story. The PRD's commitment is the *separation* — system-correctness rules and user-editable defaults must not be tangled in the same files — so that whatever mechanism we land on can layer cleanly. Domain markdown is vendored from artokun's skills tree under attribution per [ADR-0008](adr/0008-mcp-server-artokun-comfyui-mcp.md).

### Storage layout

```
my-experiment/
├── .git/                   ← optimus-managed
├── goal.yaml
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
│           └── evaluation_result.json   ← scrubbed; this is what reaches the commit envelope
├── workflows/              ← assembled API workflows (transient)
└── clo/
    ├── manifest.json       ← optimus manifest with platform: comfy-opt
    ├── policy.yaml         ← optimus policy with platform_policy.tuning
    ├── runner.py           ← plugin runner script (per optimus revision)
    ├── evaluator.py        ← plugin evaluator script (per optimus revision)
    └── memory/             ← optimus-managed lessons / failed_directions
```

Three storage tiers with distinct trust and lifecycle characteristics:

- **Per-iteration artifacts and traces** (`output/<run-id>/<iter-id>/`): frames, contact sheets, ComfyUI output media, raw VLM responses, `runner_output.json` snapshot, and any per-iteration agent transcripts comfy-opt chooses to retain for user post-hoc review. This path is plugin-rooted, comfy-opt-configured, **outside** the per-iteration worktree (`.clo-worktrees/<iter>` is torn down by optimus), and **outside** optimus's `trace_dir` (which optimus may legitimately worktree-scope). The directory is on the user's disk only — never transmitted, never committed. Confidentiality is local-machine; no PII boundary is crossed by writing here.
- **Optimus traces** (`trace_dir`): owned by optimus, comfy-opt does not write here and does not depend on its lifecycle.
- **Git commit envelope**: only the scrubbed `EvaluationResult` (numeric `aggregate_metrics` + scrubbed `details`) and post-`post_process` agent-evaluator prose. Durable, potentially shared chain history. The invariant is "commits carry insights, not logs" — raw `RunnerOutput`, stdout/stderr, and pre-scrubber agent transcripts never reach the envelope.

The plugin evaluator runs per-iteration on the *current* `RunnerOutput` only; cross-iteration access happens at well-defined seams (the commit envelope, read by planner and agent-evaluators; the `comfy_eval_artifacts` skill, which lets agents opt in to browsing prior iterations' on-disk artifacts). The pipeline does not reach into history on its own.

`ExecutionConfig.output_dir` is required to be plugin-rooted and chain-stable (already true on `adapter-refactor`). comfy-opt does not require `trace_dir` to be chain-stable — its current worktree-scoping is fine.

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
- **Optimus revision changes must be merged before comfy-opt is functional**: `PlatformAdapter` protocol with declared schemas, six agent roles including `memory_summarizer`, restructured workflow with `result_router` + split evaluators + adversarial validator, two-script plugin contract (`runner.py` + `evaluator.py`), `RunnerOutput` model, `has_comparable_output` adapter method, `CLO-Outcome` trailer + marker commits, removal of `EvaluationResult.passed` / `failure_summary` / `failure_modes` and `policy.constraints`, `max_abandoned_iterations` + `repair_attempts_cap` + `validator_retry_cap` stop conditions.

## Testing Decisions

Tests target external behavior of each module. Following optimus's pattern (mock at the LLM client boundary; never make real LLM calls in CI).

### Unit-tested deterministic core

These are pure or near-pure modules, ideal for fixture-driven unit tests:

- **`goal_schema`** — discriminator dispatch (`text_to_image` → `ImageGoal`, `text_to_video` → `VideoGoal`); priority-weights normalization (`{a: 3, b: 1}` → `{a: 0.75, b: 0.25}`); top-level `extra` passthrough; nested `extra="forbid"` rejection; output-space regex catches workflow language in `improvement_pressure`.
- **`workflow_format`** — round-trip a fixture UI workflow through `ui_to_api` then `api_to_ui` (with no overrides) yields the original; widget-array ordering preserved; link reconstruction correct.
- **`decomposition`** — connections never appear as surface keys; every value-shaped input does; one-node-one-file invariant; deterministic grouping for known node types; `misc.yaml` fallback for unknown types.
- **`assembler`** — surface overrides merge correctly; frozen keys not in override dict are not touched; goal-pinned inputs override policy-allowed surface values; assembled workflow is structurally equal to template when surfaces are empty.
- **`tuning_policy`** — precedence chain (goal pin > policy freeze > tunable); `is_tunable` queries; coverage of edge cases.
- **`objective_metrics`** — fixture image/video → known-good metric ranges.

### Integration-tested I/O modules

- **`comfy_client`** — against a fake ComfyUI HTTP fixture (recorded responses for `/prompt`, `/object_info`, `/history/<id>`, output retrieval). Cover: success path, graph-rejection, runtime error, unreachable / timeout.
- **`runner_script`** + **`adapter.has_comparable_output`** — end-to-end against a fake ComfyClient. Cover: ComfyUI accepted + completed + decoded → `True`; rejected → `False`; runtime-error → `False`; missing-output → `False`; undecodable-output → `False`.
- **`evaluator_pipeline`** — end-to-end on a `RunnerOutput` fixture with a stub `MediaCritic` returning fixed `MediaAnalysisResult`. Cover: image flow (no segments), video flow (segmented), scrubber removes sensitive spans while preserving numerics.
- **`pii_scrubber`** — fixture inputs with known sensitive patterns; assert scrubbed outputs preserve numeric fields and replace the right text spans.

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
- **Model-compatibility solver.** The proposer relies on the validator (and its prompts) to avoid bad model+sampler combos. No automatic compatibility check beyond ComfyUI's graph validation.
- **Local evaluator GPU-time budgeting.** `CostTracker` continues to capture only optimus-side LLM cost.
- **VLM choice abstraction beyond `MediaCritic`.** MVP ships `ContactSheetVLMAnalyst`; the protocol exists for future `ViTAnalyst` but no second implementation in MVP.
- **Quality threshold gates.** No "minimum semantic alignment" or similar hard gates; low-fitness results commit as `success`. See [ADR-0006](adr/0006-no-quality-threshold-hard-gates.md).

## Open Items

Tracked for resolution during implementation; none gate the architecture above.

- **Attach-mode log-capture shim.** Optimus issue #13 finalized `RunnerOutput.stdout/stderr` as `str | None`. Subprocess-launched mode captures directly and returns strings; attach-mode (user-launched ComfyUI) returns `None` until a small HTTP shim or process-attach strategy is built. `None` is a valid steady state; the failure_evaluator must handle it without confusing it with `""`.
- **License verification for vendored skills.** Confirm the artokun skills directory's license (the npm package is MIT) before vendoring any markdown into `comfy_opt/skills/domain/`.
- **ComfyUI cache-determinism.** Empirical check that our assembler produces byte-identical node JSON for unchanged surfaces across iterations, so ComfyUI's node-input-keyed execution cache reuses model loaders / VAE encode-decode across iterations. Risk: every iteration is a cold start if the assembler is sloppy with key ordering or float repr.
- **`validate_workflow` schema target.** Artokun's MCP `validate_workflow` was last audited against ComfyUI 0.3.x–0.4.x. Confirm it matches the user's actual ComfyUI version, or have a fallback strategy (defer validation to actual submission).
- **Export auto-layout algorithm.** Minimum-overlap grid placement vs. full re-layout via a graph-layout library — left open per Implementation Decisions § "Export auto-layout."
- **`cancel_current` / `clear_queue` semantics.** When does the runner need them? On timeout? On abandon? Flag for runner-implementation.
- **video output retrieval through ComfyUI.** Stock ComfyUI writes video outputs to its `output/` directory; we read from disk. Confirm the disk layout for video formats matches our `output/<run-id>/<iter-id>/` mapping.

## Further Notes

- Agent-role *content* — prompt addenda, mutation taxonomies, failure-pattern catalogs, skill files — is designed in the companion [agent-design.md](agent-design.md). This PRD owns the contract surfaces; that doc owns what flows through them.
- An earlier-iteration `starter.md` framed comfy-opt as a population-based evolutionary system (Pareto fronts, batch_evaluator, hard quality gates). That doc has been retired; comfy-opt is single-chain (ADR-0001), commits low-fitness results normally (ADR-0006), and keeps multi-axis information as diagnostic prose in `EvaluationResult.details`.
- The PRD assumes the optimus revision (`../optimus/docs/revision.PRD.md`) is **complete and merged before comfy-opt implementation begins**. None of its dependencies can be polyfilled from comfy-opt's side.
- Nine ADRs in `docs/adr/` cover the load-bearing decisions. Read them alongside this PRD.
- Node-ID stability under structural mutation is governed by [ADR-0009](adr/0009-node-id-stability-proposer-discipline.md): surviving nodes keep their original IDs, new nodes get fresh non-colliding IDs, removed nodes drop their surface entries. The validator's mechanical pre-check verifies no surviving node was renumbered.
- The `CONTEXT.md` glossary uses canonical terms throughout this PRD. When implementing, prefer those terms over synonyms — particularly: **plugin evaluator** (the `evaluator.py` script) vs **agent evaluator** (the LLM `success_evaluator` / `failure_evaluator` roles); **`has_comparable_output`** (not `passed`); **outcome** (`success | revise | abandoned`, not `passed: bool`).

### Responses to optimus PRD open questions

- **OQ1 (Manifest.contracts adequacy for adversarial validator).** Sidestepped: comfy-opt sources its rules from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs rather than `Manifest.contracts`. The adapter's validator addendum + context provider injects these directly. See [ADR-0004](adr/0004-validator-as-adversarial-agent.md). Recommend optimus document `GenericPlatformAdapter`'s adversarial validator as a no-op until a concrete need extends `Manifest.contracts`.
- **OQ3 (commit envelope shape).** comfy-opt's ADR-0005 commits to a shared base envelope with outcome-specific extensions; promote from "suggested default" to decided.
- **OQ4 (revise-commit artifacts).** comfy-opt commits the scrubbed `EvaluationResult` (numeric `aggregate_metrics` + scrubbed `details`) only. Heavy artifacts (frames, contact sheets, raw VLM responses, ComfyUI output media) stay on disk under `output/<run-id>/<iter-id>/`. Promote to decided.
- **OQ7 (artifact location vs worktree).** Resolved on `adapter-refactor`: `output_dir` is plugin-rooted and chain-stable (`repo_path / "clo" / "output" / <run-id> / <iter-id>`), distinct from `trace_dir`. comfy-opt writes all artifacts and any per-iteration retained traces under `output_dir` and does not require `trace_dir` to be chain-stable — its worktree-scoping is acceptable and arguably good hygiene (raw, pre-scrubber content auto-destroys with the worktree). Per § Storage Layout, the trust boundary is enforced at the commit envelope, not at the on-disk trace location.
- **OQ8 (failure-path PII scrubbing).** The original framing in optimus's review was wrong about *where* the trust boundary lies for comfy-opt. The success_evaluator and failure_evaluator are both **trusted** (configured against confidentiality-preserving LLM endpoints in target deployments) and they need raw `RunnerOutput` / `EvaluationResult` to do their job. The boundary is on their **outputs**, between the evaluator agents and {planner, proposer, memory_summarizer, durable commit envelope} — the latter consumers may call hosted APIs and the commit envelope is durable chain history. comfy-opt scrubs at both agent-evaluator outputs, not at runner.py and not at end-of-evaluator.py. See [ADR-0007](adr/0007-evaluator-as-multi-stage-pipeline.md). This implies a new optimus seam: an adapter-side post-processing hook for agent outputs (e.g. `post_process(role, agent_output) -> agent_output`). Recommend optimus expose this explicitly rather than forcing comfy-opt to monkey-patch the evaluator executors.
- **OQ9 (RunnerOutput transport).** comfy-opt treats `RunnerOutput` as a workflow message; persistence as `runner_output.json` under `output/<iter-id>/` is plugin-side convention for post-hoc inspection, not an optimus contract. Confirm one-liner: "Optimus does not require `RunnerOutput` persistence; adapters may persist to `output_dir` for inspection."
