# Evaluator pipeline and seed replicas

## Outcome

A user can compare image outputs against a goal, see variation across seeds and tell missing evidence from a poor score. Retained images can be scored under a changed goal without rendering again.

## Attributable evidence

Each output and aggregate identifies what was evaluated, the evaluator version, the relevant axis or element and any missing evidence. Readers can distinguish a failed replica, an unavailable analyst and an element the analyst could not judge.

## Ownership

The operator defines the objective upstream, in the goal spec and bindings that import-and-goal established. comfy-opt owns the evaluator's semantics, output identity, the output layout, `COMFY_OPT_RUN_ID`, reference binding, and the status and results manifest schemas. Optimus owns `clo evaluate` and `clo optimize`, adapter discovery and experiment history, and consumes only the evaluation result its adapter contract defines.

## Behavior

- **Seed replicas.** A run renders one surface configuration several times, four by default and configurable, varying only its seed inputs. A seed input is found by its name or by the node catalog's marking of it as a seed widget. Each is resolved by goal pin, then surface value, then a deterministic draw, so re-running reproduces the seeds. When no seed input varies, the run renders once. The manifest records each replica's seeds and the seed strategy.
- **Dedupe.** Replicas whose output files are byte-identical are scored once and the score is applied to each.
- **Partial batches.** A run in which some replicas failed and at least one output decoded is still comparable. The failed replicas keep their slots with their status, and the decoded and total counts are reported.
- **Objective metrics.** Each decoded output gets deterministic image measures (sharpness, brightness, contrast, clipping). They are evidence beside the axis scores and do not enter the blend.
- **Vision analyst.** A replaceable analyst scores each unique output on every goal axis from 0 to 1 and judges each goal element as present, absent or not judgeable. The operator configures the analyst endpoint. Its prose (rationales, issues, improvement pressure) describes observable media only, is retained beside the run's files, and never enters the manifest or the evaluation result.
- **Aggregation.** Each scored output's blend is the weighted sum of its axis scores. The run's blend is the median of those blends, and each axis's aggregate is the median of that axis. The spread of the blend across replicas, and an instability summary with a bimodality warning, are reported when at least two replicas were scored.
- **Output checks.** Each required element yields a check that it is present, and each forbidden element a check that it is absent. On each scored output a check is passed, failed, or unverified when the analyst could not judge it or could not run. Across outputs a check fails when it failed on any output, is unverified when it failed nowhere but lacked evidence somewhere, and passes otherwise. Checks are evidence: they do not change scores, comparability or the run's state.
- **Evaluation result.** Report numeric measurements separately from output checks. Preserve run identity, replica counts, seed strategy, instability and each check's status.
- **Re-scoring.** `comfy-opt rescore` takes an earlier run directory and scores its retained outputs under the target's current goal as a new run, without contacting ComfyUI. The new manifest names the source run, and each output keeps the identity it was rendered under.

## Acceptance criteria

- A standalone evaluation of an image workflow with one seed input writes four replicas, each with recorded seeds, and running it again with the same target state and chain seed records the same seeds.
- A goal pin on the seed input renders one replica and reports the goal-pinned strategy; a seed fixed in a surface file reports the clamped strategy.
- A seed input that only the catalog identifies (a custom node's differently named seed widget) is varied across replicas.
- With two of four replicas byte-identical, the analyst is called three times and all four outputs carry scores.
- With one replica failing at runtime and three decoding, the run is comparable, three outputs are scored, the failed slot keeps its status, and the counts read three decoded of four.
- Each scored output carries its identity, its objective metrics, a score for every goal axis, a detection for every goal element, its output checks and the evaluator version, and the manifest's numeric part holds no prose.
- The blend aggregate equals the median of per-output blends, not the blend of axis medians, in a case where the two differ.
- A bimodal batch raises the bimodality warning; a tight batch does not.
- A required element detected on three outputs and absent on one has an aggregate check `failed`; a forbidden element the analyst could not judge on any output is `unverified`.
- An unreachable or malformed analyst leaves the affected outputs `evaluator_failed_with_image`, records the missing evidence by kind, and the run fails with `evaluator_failed` only when nothing was scored.
- A run with no analyst endpoint configured still renders and stays comparable. Its outputs carry objective metrics and no scores, every check is unverified with the reason `analyst_not_configured`, and no blend or axis aggregate is reported.
- `comfy-opt rescore` on a completed run under a goal with a changed axis writes a new run whose manifest names the source, scores the changed axis, keeps the original output identities and seeds, and makes no ComfyUI call.
- Rescoring requires an analyst and verifies retained files against their recorded digests within the source run. It preserves the original run and refuses a destination already in use.

## Scope boundaries

This story covers images. Optimus owns automatic selection during optimization. Scoring cannot discard an output.

## Open questions

None for the current image evaluator.
