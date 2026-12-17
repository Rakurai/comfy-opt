# PlatformAdapter and skill composition

Optimus exposes a `PlatformAdapter` Protocol; concrete adapters subclass `BasePlatformAdapter` (the no-op-defaults base, in `clo.adapters`). comfy-opt's `ComfyOptPlatformAdapter` is one such concrete adapter, registered as `platform: comfy-opt` via the `clo.platforms` entry point in our `pyproject.toml`. It is **not** the framework's only adapter: `CLISubprocessAdapter` (also in `clo.adapters`) is the built-in concrete for the two-script `clo/runner.py` + `clo/evaluator.py` plugin contract, scaffolded by `clo scaffold`. comfy-opt has its own plugin layout (`template.json` + `surfaces/` + `goal.yaml` + `clo/`) and its own scaffolder (`comfy-opt import`); it does not use `CLISubprocessAdapter`.

*Delivery status.* The published adapter implements the execution methods and `role_runner`. The prompt addenda, `context_provider`, proposer-check hooks, `post_process`, the read skills named below and the critic's and output transform's `typed_call` use are pending design.

The adapter contributes per-role prompt **addenda** (appended to optimus-owned base prompts) and a single `context_provider(role, ctx, msg)` dispatcher serving the four LLM-driven primary **Roles** (per ADR-0011):

- `patch_proposer` (with the **Proposer check** as its check stage — combines the `adapter.proposer_precheck` mechanical layer with one **Proposer critic** advisory LLM call invoked through `adapter.proposer_check`; see ADR-0004)
- `success_evaluator`
- `failure_evaluator`
- `experiment_planner`

Memory is planner-internal state (per ADR-0011): the planner reads `prior_terminal: IterationTerminal | None` from `IterationInput` and renders chain history into prompt-ready form inline. There is no `write_memory` adapter hook and no `clo/memory/` directory.

Plus runtime methods: `scaffold_check(plugin_dir, manifest)`, `run(...) -> RunnerOutput`, `has_comparable_output(RunnerOutput) -> bool`, `evaluate(RunnerOutput, ...) -> EvaluationResult`. Diff-time hooks: `proposer_precheck(diff, run)` and `proposer_check(diff, ctx, plan, prior)`. Output-boundary hook: `post_process(role, ctx, output)`. Per-role wrapping hook: `role_runner(role)` returns comfy-opt's custom **RoleRunner**.

The adapter declares two Pydantic schemas as class attributes — `platform_config_schema` (validates `manifest.platform_config`) and `platform_policy_schema` (validates `policy.platform_policy`) — which the optimus registry checks at load time.

Adapters do **not** construct `Agent` instances directly for primary roles. Optimus owns agent construction inside the call machinery; the adapter contributes prompt fragments, context providers, and the `RoleRunner` that wraps each role's call (per ADR-0013, the RoleRunner selects the role's endpoint by tier — frontier vs local — and adds audit logging and debug capture around the framework's call; there is no wire check). For adapter-internal LLM calls (the **VisualAnalyst** VLM call inside the plugin evaluator, the **Proposer critic** call inside `adapter.proposer_check`), comfy-opt invokes optimus's `typed_call` primitive directly, with the same adapter-side wrapping applied at the call site. *Superseded for the VisualAnalyst by ADR-0018:* the analyst calls its endpoint through a comfy-opt-owned HTTP client and does not use `typed_call`.

For skills, comfy-opt reuses optimus's existing skills (`history_explorer`, `surface_reader`, `patch_writer`, `patch_validator`, `diff_reader`) unchanged and **adds ComfyUI-grounded read skills**: `comfy_workflow_inspector`, `comfy_goal_reader`, `comfy_eval_artifacts`. ComfyUI node-catalog access is via the MCP server's node-catalog capability (per [ADR-0008](0008-mcp-server-artokun-comfyui-mcp.md)), not a comfy-opt-side skill — there is no offline catalog cache.

comfy-opt also operates one **internal LLM agent** (the **Output transform**, per [ADR-0007](0007-evaluator-as-multi-stage-pipeline.md)) invoked from `adapter.post_process(role, ctx, agent_output)` for the two agent-evaluator roles. The Output transform is not a Role — it lives entirely inside the adapter. Its prompt composes through the same layered `skills.yaml` machinery as the other prompt-bearing entries, but its activation derives from `goal.trusted.yaml`: present with trusted content → it scrubs, absent → it is identity. Its prose-vs-structure pass-through invariant is enforced by adapter code (an adapter-owned prose allowlist), not trusted to the prompt. It redacts trusted *content* the evaluators echoed; there is no trust flag to clear (ADR-0013).

A live ComfyUI instance is assumed available to the entire comfy-opt system. comfy-opt does not duplicate any capability ComfyUI already exposes (node catalog, graph validation, model listing). Catalog queries hit ComfyUI directly; no offline cache is maintained.

## Why

- Pure prompt customization (no extra skills) leaves the proposer ungrounded — it hallucinates node IDs and parameter names.
- Replacing optimus's skills wholesale is more invasion than necessary; the file-shaped operations (`read_file`, `write_file`, surface compliance) generalize cleanly to surface yaml.
- Adapter-as-prompt-contributor (rather than adapter-as-agent-factory) keeps optimus in control of agent instantiation and the call machinery; the adapter wraps each call with policy concerns (trust, audit, debug capture) via the `RoleRunner` seam without reimplementing the call.
- Per-role declared schemas for `platform_config` / `platform_policy` give early, typed validation rather than fail-late KeyErrors at iteration time.

## Consequences

- comfy-opt depends on a reachable ComfyUI for the full lifecycle, including `clo scaffold-check` — a stronger requirement than `CLISubprocessAdapter`'s fully-offline scaffold check (it just looks for the two scripts).
- The intended design overrides every advisory hook on `BasePlatformAdapter` in `ComfyOptPlatformAdapter`: prompt addenda for the four primary roles, the single `context_provider` dispatcher, both proposer-check hooks, `post_process` for the two agent-evaluator roles, and `role_runner` for all four primary roles. Only `role_runner` is delivered.
- Two scaffolders coexist on the user's machine once comfy-opt is installed beside optimus: `clo scaffold` (CLI-subprocess plugin layout) and `comfy-opt import` (comfy-opt's workflow layout). They are distinct; users following the comfy-opt path do not interact with `clo scaffold`. The architecture document's "Two entry surfaces" section covers the user-visible split.
- `BasePlatformAdapter`'s `has_comparable_output` default (`exit_code == 0`) belongs to `CLISubprocessAdapter`'s lineage, not comfy-opt's MCP-driven runner — comfy-opt overrides `has_comparable_output` to consult the structured `RunnerOutput.artifacts["comfy_error"]` + `replicas[i].decoded` shape.
