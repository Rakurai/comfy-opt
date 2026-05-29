# Evaluator is a multi-stage pipeline with a PII trust boundary

The evaluation chain is not a single agent and not a single script. It is an ordered pipeline of stages, split across the **two-script plugin contract** (`runner.py` + `evaluator.py`) introduced by the optimus revision and configured via `manifest.platform_config`:

**`runner.py`** (produces `RunnerOutput`):
1. Workflow execution — assembler → ComfyUI HTTP `/prompt` → completion poll → collect artifacts (output paths, ComfyUI response payloads, stdout/stderr, exit info). No interpretation, no scrubbing — `RunnerOutput` carries raw media references and raw logs.

**Router** consults `adapter.has_comparable_output(runner_output)`. On `False` the failure_evaluator runs directly off `RunnerOutput`; the stages below do not execute.

**`evaluator.py`** (produces `EvaluationResult`, only when routed to success):

2. Frame sampling (per segment + whole).
3. Objective metrics (blur, brightness, flicker — deterministic).
4. **VisualAnalyst** (pluggable: `ContactSheetVLMAnalyst` for MVP, `ViTAnalyst` future) — goal-aware critique, per-axis scores, structured `issues` / `positive_traits` / `detected_elements`.
5. Cross-segment analysis (consistency checks).
6. Aggregation (per-axis scores → primary metric via `priority_weights`; replicas → median).
7. `EvaluationResult` assembly (`aggregate_metrics` + `details`; no `passed`, no `failure_summary`, no `failure_modes` — those fields are gone in the revised optimus).

The trust boundary is **not** between the runner and the agent evaluators. The success_evaluator and failure_evaluator are trusted: they are configured against locally-hosted / confidentiality-preserving LLM endpoints in target deployments, and their inputs (raw `EvaluationResult` from the plugin evaluator on the success path; raw `RunnerOutput` on the failure path) may legitimately contain unredacted media references and log content.

The boundary lies on the **outputs** of the agent evaluators — between the evaluator agents and the **planner**, **proposer**, **memory_summarizer**, and the durable git **commit envelope**. Those downstream consumers may call out to hosted model APIs (which may log inputs) and they appear in the chain history that gets read by future runs. Anything an evaluator agent inlines into its commit envelope (success summary prose, failure diagnosis, repair_direction, revise_direction, quoted log excerpts) crosses that boundary.

Scrubbing therefore happens at two adapter-side post-processing steps:

- **Success-evaluator output scrub**: comfy-opt's adapter post-processes the `success_evaluator`'s commit envelope, scrubbing free-text fields before optimus commits and before downstream agents read it.
- **Failure-evaluator output scrub**: comfy-opt's adapter post-processes the `failure_evaluator`'s analysis (diagnosis, repair_direction, revise_direction, quoted-evidence prose), scrubbing before either the in-iteration loop-back to the proposer (with repair direction as injected context) or the durable revise/abandoned commit.

Both invocations share the same `pii_scrubber` module; numeric metrics pass through unchanged.

The seam optimus offers for this is the per-role context provider / output handler (TBD on the exact hook — see consequences). Until that lands, comfy-opt may need to wrap the agent-evaluator outputs at the adapter level via whatever post-processing affordance optimus exposes.

Segment specification is per-experiment policy: `policy.yaml.platform_policy.evaluator.segments` is a list of `(start, length)` tuples. Default for video: three 1.5-second windows with 0.5s overlap.

## Why

- The runner/evaluator boundary aligns with the router seam: `runner.py` produces evidence usable by either the success or failure path; `evaluator.py` only runs on the success path. Putting frame sampling / VLM inside `runner.py` would waste work on rejected workflows and force the failure_evaluator to wade through irrelevant scoring artifacts.
- A locally-hosted VLM and locally-hosted evaluator agents are required for confidentiality in target projects. That trust model is what allows raw `RunnerOutput` and raw `EvaluationResult` to reach the evaluator agents — the boundary is only at their *outputs*, where prose may quote sensitive content forward to remote planner/proposer endpoints.
- Scrubbing on the runner side would corrupt the very artifacts the success path's evaluator pipeline needs to score against (media files, log evidence). Scrubbing on the evaluator-output side preserves all upstream evidence and only sanitizes the prose that actually leaves the trusted zone.
- Future replacement of the contact-sheet vision model with a video-native ViT is a known direction. A `VisualAnalyst` interface lets that swap happen without touching the rest of the pipeline.

## Consequences

- The PII scrubber is invoked **at the agent-evaluator output boundary on both paths** (success_evaluator output, failure_evaluator output) — not inside `runner.py`, not at the end of `evaluator.py`. The boundary is between the evaluator agents and the durable/remote-callable consumers (planner, proposer, memory_summarizer, commit envelope).
- This requires an adapter-side hook for post-processing agent outputs. The optimus `PlatformAdapter` protocol does not currently expose this seam explicitly; comfy-opt's needs make it a candidate addition (e.g. `post_process(role, agent_output) -> agent_output`). Flagged for the optimus team — see PRD open-questions response.
- Optimus's `CostTracker` does not capture local-evaluator GPU time — a separate ledger; a future `evaluator_budget_seconds` policy field may be needed, deferred for MVP.
- The `MediaAnalysisResult` schema is per-task discriminated (`ImageAnalysisResult`, `VideoAnalysisResult`) with a closed axis set per task. `priority_weights` keys must match the schema's axes.
- `improvement_pressure` strings (and similar VLM prose fields) are validated at schema load time against a regex blocklist of workflow language (nodes, samplers, CFG, LoRAs, schedulers). Structural enforcement of "plugin evaluator describes problems, planner prescribes fixes."
- Heavy artifacts (frames, contact sheets, raw VLM responses, ComfyUI output media) live on disk under `output/<run-id>/<iter-id>/`, a stable plugin-rooted path **outside** the per-iteration worktree (`.clo-worktrees/<iter>` is torn down). comfy-opt expects optimus's `ExecutionConfig` to expose a stable `output_dir` (or a `trace_dir` documented as stable across the chain) for this purpose — optimus open question 7.
- The commit envelope carries the scrubbed agent-evaluator output (which references the unscrubbed numeric `aggregate_metrics` from `EvaluationResult`) only. `RunnerOutput` and `EvaluationResult` themselves are workflow messages between executors; comfy-opt persists snapshots under `output/<iter-id>/` for inspection but optimus does not require persistence.
