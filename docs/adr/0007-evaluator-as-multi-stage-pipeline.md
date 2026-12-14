# Evaluator is a multi-stage pipeline with a sidecar-derived Output transform at the trust boundary

The evaluation chain is not a single agent and not a single script. It is an ordered pipeline of stages, split across the **two-script plugin contract** (`runner.py` + `evaluator.py`) and configured via `manifest.platform_config`:

**`runner.py`** (produces `RunnerOutput`):
1. Workflow execution — assembler → ComfyUI HTTP `/prompt` → completion poll → collect artifacts (output paths, ComfyUI response payloads, stdout/stderr, exit info). No interpretation, no scrubbing — `RunnerOutput` carries raw media references and raw logs.

**Router** consults `adapter.has_comparable_output(runner_output)`. On `False` the failure_evaluator runs directly off `RunnerOutput`; the stages below do not execute.

**`evaluator.py`** (produces `EvaluationResult`, only when routed to success):

2. Frame sampling (per segment + whole).
3. Objective metrics (blur, brightness, flicker — deterministic).
4. **VisualAnalyst** (pluggable: `ContactSheetVLMAnalyst` for MVP, `ViTAnalyst` future) — goal-aware critique. Emits `MediaAnalysisResult` (per-task discriminated): structurally-closed `issues` / `positive_traits` / `detected_elements` / `improvement_pressure`, and open-keyed `axis_scores` whose keys mirror the user-declared **Goal axes** in `goal.yaml`.
5. Cross-segment analysis (consistency checks).
6. Aggregation (per-axis scores → primary metric via normalized `Goal.axes` weights; replicas → median).
7. `EvaluationResult` assembly (`aggregate_metrics` + `details`).

The trust boundary is **not** between the runner and the agent evaluators. The success_evaluator and failure_evaluator are trusted: they are configured against locally-hosted / confidentiality-preserving LLM endpoints in target deployments, and their inputs (raw `EvaluationResult` from the plugin evaluator on the success path; raw `RunnerOutput` on the failure path) may legitimately contain unredacted media references and log content.

The boundary lies on the **outputs** of the agent evaluators — between the evaluator agents and the **planner**, **proposer**, and the durable git **commit envelope**. Those downstream consumers may call out to hosted model APIs (which may log inputs) and they appear in the chain history that gets read by future runs. Anything an evaluator agent inlines into its commit envelope (success summary prose, failure diagnosis, repair_direction, revise_direction, quoted log excerpts) crosses that boundary.

Boundary transformation is sidecar-derived: present when `goal.trusted.yaml` declares trusted content, identity otherwise. comfy-opt provides an **Output transform** hook that runs at two adapter-side post-processing steps via optimus's `PlatformAdapter.post_process(role, ctx, agent_output)`:

- **Success-evaluator output transform**: `post_process(role="success_evaluator", …)` runs the configured transform against the commit envelope before optimus commits and before downstream agents read it.
- **Failure-evaluator output transform**: `post_process(role="failure_evaluator", …)` runs the transform against the `FailureAnalysis` (its `diagnosis` prose; `repair_target` / `repair_direction` / `revise_direction` pass through structurally) before either the in-iteration loop-back to the proposer (with repair direction as injected context) or the durable revise commit.

Both invocations share a single **Output transform** — an LLM call whose prompt composes through the same layered `skills.yaml` machinery as the other prompt-bearing entries, not a user-authored mandate. The same call serves both boundaries; per-boundary parameterization is the framework schema it reads (`SuccessAnalysis` vs. `FailureAnalysis` — see below). It returns the same Pydantic instance with prose fields rewritten to redact trusted content.

**The transform's existence is derived, not configured.** Its *activation* and its redaction data come solely from `goal.trusted.yaml`: chain start generates the trusted `name: value` redaction pairs plus any optional free-prose chunks the user added to the sidecar (e.g. `scrub_mandate`) as a trusted composition input. Sidecar present with trusted content → the generated `trusted-content` skill mounts on the transform and the scrubber runs. Sidecar absent, or trusted fields empty → the transform is identity and the raw agent-evaluator output reaches the durable commit envelope as-is. There is no `enabled` flag and no separate mandate file; the sidecar is the single trust input (ADR-0013). The model is configurable; the system-default transform contract is fixed infrastructure.

**The wire schemas are optimus's, not comfy-opt's** (ADR-0016). The success_evaluator emits optimus's `SuccessAnalysis = {lesson, success_summary}`; the failure_evaluator emits `FailureAnalysis = {diagnosis, repair_target, repair_direction, revise_direction}`. comfy-opt does not own these shapes, so there is no `SuccessEnvelope` / `Diagnosis.category` / `PreservationCandidate` to walk — the richer interpretation lives in prompt taxonomy + `EvaluationResult.details` / `output_dir`, off the wire.

**System-enforced invariant (independent of the rendered prompt):** the optimus role schemas are plain strings (ADR-0016), so comfy-opt cannot tag prose fields on them. The defensive merge in `output_transform.py` instead carries an adapter-owned prose allowlist keyed by schema — `SuccessAnalysis → {lesson, success_summary}`, `FailureAnalysis → {diagnosis}`. Allowlisted fields come from the *transformed* output; every other field, including any the framework adds later, comes from the *original*. The control-flow fields — `repair_target`, `repair_direction`, `revise_direction` — can never be corrupted by the scrubber. With the framework's two-/four-field schemas the protected surface is small but real: the allowlist fails safe (an unknown field is sourced from the original), keeping the routing decision safe from the redaction pass.

`PlatformAdapter.post_process(role, ctx, agent_output)` is the optimus hook comfy-opt uses to plug in the Output transform; it fires at the executor emit point on the success/failure evaluator messages, after `drive_role` returns (it is **not** inside the RoleRunner). Audit-log emission (which calls were scrubbed) is recorded by the comfy-opt **RoleRunner**; the transform call itself is comfy-opt's own `typed_call` invoked from within `post_process`.

Segment specification is per-experiment policy: `policy.yaml.platform_policy.evaluator.segments` is a list of `(start, length)` tuples. Default for video: three 1.5-second windows with 0.5s overlap.

## Why

- The runner/evaluator boundary aligns with the router seam: `runner.py` produces evidence usable by either the success or failure path; `evaluator.py` only runs on the success path. Putting frame sampling / VLM inside `runner.py` would waste work on rejected workflows and force the failure_evaluator to wade through irrelevant scoring artifacts.
- A locally-hosted VLM and locally-hosted evaluator agents are required for confidentiality in target projects. That trust model is what allows raw `RunnerOutput` and raw `EvaluationResult` to reach the evaluator agents — the boundary is only at their *outputs*, where prose may quote sensitive content forward to remote planner/proposer endpoints.
- Transformation on the runner or evaluator-pipeline side would corrupt the very artifacts the success path's evaluator pipeline needs to score against (media files, log evidence). Transformation on the evaluator-output side preserves all upstream evidence and only rewrites the prose that actually leaves the trusted zone.
- Deriving the transform from the sidecar rather than a hand-authored mandate keeps "what must be redacted" tied to the single declaration of what is confidential (`goal.trusted.yaml`). The user declares *values* (and optionally free-prose redaction notes); chain-start prompt composition injects those as trusted transform input. A deployment with no confidential content writes no sidecar and pays nothing — the transform is identity. The system-enforced prose-vs-structure split keeps it safe — the prompt cannot break metrics or routing.
- Future replacement of the contact-sheet vision model with a video-native ViT is a known direction. A `VisualAnalyst` interface lets that swap happen without touching the rest of the pipeline.

## Consequences

- The Output transform is invoked **at the agent-evaluator output boundary on both paths** (success_evaluator output, failure_evaluator output) — not inside `runner.py`, not at the end of `evaluator.py`. The boundary is between the evaluator agents and the durable/remote-callable consumers (planner, proposer, commit envelope).
- When a sidecar is present, the transform adds one LLM call on the success path and one on the failure path per iteration. With no sidecar the cost is zero and `post_process` is identity. The transform runs on the local (trusted-safe) tier, since it reads raw trusted content. There is no `Trusted` flag to clear (ADR-0013); the transform's job is to redact trusted content the evaluators echoed before that prose crosses to the frontier roles / durable history.
- **Both transform failure modes Halt the chain.** The transform is not a Role and cannot abandon an iteration. A transient failure (endpoint down) and a schema burnout (malformed merge after retry cap) both raise `TransientCallError` to a chain Halt — emitting unscrubbed output to avoid a halt would leak exactly the content the scrubber exists to redact. There is no `output_transform_malformed_*` abandon reason (it would name an abandon the framework cannot produce, since the transform is not a framework Role).
- The pass-through invariant on numeric/enum/structural-id fields is enforced in the defensive merge regardless of user prompt. Tests assert the merge holds even when the mocked agent returns garbage in those fields — the load-bearing test of the whole mechanism.
- The `MediaAnalysisResult` schema is per-task discriminated (`ImageAnalysisResult`, `VideoAnalysisResult`) with **structurally-closed** fields and **open-keyed `axis_scores`** mirroring user-declared **Goal axes** (per CONTEXT.md). The schema does not enforce output-space discipline; the analyst's prompt establishes it. The Output transform may also catch violations if the sidecar's redaction notes call for it, but observation-space discipline does not depend on a sidecar being present.
- Heavy artifacts (frames, contact sheets, raw VLM responses, ComfyUI output media) live on disk under `output_dir/<run-id>/<iter-id>/`, the chain-stable plugin-rooted path **outside** the per-iteration worktree (worktrees are torn down each iteration).
- The commit envelope carries the post-Output-transform agent-evaluator output (which references the untransformed numeric `aggregate_metrics` from `EvaluationResult`) only. When the transform is unconfigured the raw agent output is committed directly. `RunnerOutput` and `EvaluationResult` themselves are workflow messages between executors; comfy-opt persists snapshots under `output_dir/<iter-id>/` for inspection.
