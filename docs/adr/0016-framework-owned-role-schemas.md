# Role response schemas are optimus's; comfy-opt's richness lives off the wire

## Context

comfy-opt's early agent design defined rich adapter-owned Pydantic schemas as the role outputs: a `SuccessEnvelope` (axis summaries, strengths/weaknesses, preservation candidates, `win_worth_keeping`, `classification`), a `FailureAnalysis` with a categorical `Diagnosis` enum + `confidence`, an `ExperimentPlan` with strategy/mutation-ladder fields, a `ProposerResult` carrying an inspection trace + alignment self-check, and a `ProposerCheckObjection` with a closed `rule` enum + `target` + `evidence_refs`.

Optimus does not allow this. Each role's `response_format` is **hardcoded** in a module-level `RoleSpec` constant (`workflow/role_specs.py`), and `drive_role` passes it straight to `run_role`. The frozen schemas (`clo/models/agents.py`) are minimal: `ProposerResult = {rationale}`, `SuccessAnalysis = {lesson, success_summary}`, `FailureAnalysis = {diagnosis, repair_target, repair_direction, revise_direction}`, `ExperimentPlan = {hypothesis, target_surfaces, change_strategy, expected_impact, stop_recommendation, stop_reason}`. There is no adapter hook to override a role's `response_format`.

This is not an oversight. Optimus **owns the optimization loop** — it routes (repair vs revise), scores (metric deltas), commits (the envelope), halts, and abandons. Every field on a role's output schema is a control-flow input to that loop: `repair_target` *is* the router branch; `stop_recommendation` *is* the planner halt; `lesson`/`success_summary` *are* commit-envelope fields; `aggregate_metrics` *is* the improvement computation. The framework hardcodes these schemas because it is the consumer that must act on them. An adapter that could redefine them could break the loop. (`ProposerResult`'s own docstring states the principle: the diff on disk is the source of truth for *what* changed; the rationale is *why*.)

## Decision

comfy-opt accepts optimus's frozen role schemas as the wire contract. We do **not** pursue an adapter `response_format` override hook in optimus.

The discriminating test for every piece of comfy-opt richness:

> Is it a **control-flow input** optimus must route/score/commit on, or **adapter-internal interpretation/state**?

- **Control-flow input** → it already has a typed home on the framework schema; use that field. The only rich one that survives is `FailureAnalysis.repair_target ∈ {repair, revise}` — optimus has it, and it is the failure-path router branch.
- **Adapter-internal** → it lives **off the wire**, in one of:
  - **Prompt-in**: `prompt_fragment` / `context_provider` (append-only) shape what the agent writes into the framework prose fields. The success-classification taxonomy, failure-class and responsibility taxonomies, planner strategy/mutation-ladder, inspection trace, alignment self-check are all prompt content now.
  - **Bags-out**: `RunnerOutput.artifacts`, `EvaluationResult.details`, and `ExecutionConfig.output_dir` carry structured state. Anything the next planner must re-read (`replica_instability`, `seed_strategy`, `hypothesis_tested`, axis deltas) is written here and re-rendered by comfy-opt's planner `context_provider`. Optimus carries `details` but only renders `per_field`/`per_case` itself.

Consequences for the deleted types:

- `SuccessEnvelope`, the `Diagnosis` enum, `win_worth_keeping`, `confidence`, the responsibility enum — **not wire types**. Prompt taxonomy + logged detail. Nothing branches on them (`derive_best_experiment` selects on `aggregate_metrics` + `outcome`).
- The rich `ProposerCheckObjection` (`rule`/`target`/`evidence_refs`) becomes a comfy-opt-internal `ComfyObjection` that **down-projects** to optimus's wire `ProposerCheckObjection = {severity, message}` at the `proposer_precheck` return. Severity does not gate (optimus flattens any non-empty list to feedback and re-runs); it is presentation-only.
- The Output-transform merge protects `repair_target`/`repair_direction`/`revise_direction` from the scrubber via an adapter-owned prose allowlist (the merge rewrites only allowlisted prose fields and sources everything else from the original), not by annotating the framework schemas — comfy-opt cannot add `Annotated[str, Prose()]` to schemas it accepts as frozen. Small but real.

## Considered alternatives

- **Land a `response_format` override hook in optimus** (adapter supplies the role schema). Rejected: it would let an adapter break the loop optimus owns, inverting the framework/adapter boundary their ADR-0011 ("framework provides primitives, not policy") draws. The richness has perfectly good off-wire homes; the wire is for control flow.
- **JSON-in-prose** (pack rich structure into `rationale`/`lesson` strings). Rejected: defeats schema retry, and nothing downstream parses it anyway — if a consumer needs it structured, `details`/`output_dir` is the typed channel.

## Consequences

- agent-design.md's taxonomies are **prompt content**, not typed output. They remain load-bearing (especially for local-tier roles on weaker models) but as prose scaffolding + logged detail.
- comfy-opt's cross-iteration learning rides `output_dir` (chain-stable) and `EvaluationResult.details`, never a commit-envelope block — optimus's success commit body is framework-built and has no adapter-controlled fence.
- A custom `RoleRunner` may parse a richer internal model and log it, but **must return the framework schema instance** `run_role` is typed to — the runner is a transport/endpoint seam (ADR-0013), not a schema-swap seam.
