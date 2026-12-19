# Evaluation is a staged pipeline split at the router seam

Status: superseded in part. The stage order and the runner and evaluator split stand; the router, failure evaluator and success evaluator it names are not roles of the current optimus loop.

The evaluation chain is not a single agent and not a single script. It is an ordered pipeline of stages split across two adapter modules (ADR-0017) and configured through `platform_policy` and `platform_config`.

**Plugin runner** (produces `RunnerOutput`): workflow execution — assemble, submit to ComfyUI, poll, collect and decode-probe artifacts. It records raw evidence and does no interpretation.

**Router**: `adapter.has_comparable_output(runner_output)`. On `False` the failure evaluator runs directly off the runner's evidence and the stages below do not execute.

**Plugin evaluator** (produces `EvaluationResult`, only when routed to success), in order:

1. Objective metrics: deterministic image measures from each decoded output.
2. Dedupe: identical images are judged once.
3. **VisualAnalyst**: a goal-aware critique per dedupe group, behind a replaceable interface so a different model or a video-native analyst can replace it without touching the other stages.
4. Output checks and aggregation: per-axis scores to the primary metric by normalized goal weights, and replicas by median.
5. `EvaluationResult` assembly: `aggregate_metrics` plus `details`.

## Why

- The runner/evaluator boundary aligns with the router seam: the runner produces evidence usable by either the success or failure path; the evaluator runs only on the success path. Judging media inside the runner would waste work on rejected workflows and bury the failure evaluator in irrelevant scoring artifacts.
- A `VisualAnalyst` interface lets the vision model be swapped without touching the rest of the pipeline.

## Consequences

- Heavy artifacts (retained images, analyst responses, logs) live on disk under the run directory in the chain-stable output location, outside the per-iteration worktree, which is torn down each iteration.
- The analyst's prose describes observable media only. The analyst's prompt establishes that discipline; the schema does not enforce it.
- `docs/model.md` owns the stage semantics.
