# Evaluator pipeline and seed replicas

_Story from project planning, 2026-12-16, expanded at feature intake on 2026-12-16. Detail comes from the PRD at commit `018f2c8` (stories 16, 17, 17b, 17c, 19a, 19b, 24, 26, 27 and 28) and from two additions the lead approved: output checks on required and forbidden elements, and re-scoring retained outputs without rendering again. The route entry in `docs/roadmap.md` (feature 5) holds the agreed scope._

## Outcome

An optimization run scores each iteration against the user's goal instead of the walking skeleton's stub. Each iteration renders several seed replicas, with seeds resolved, deduplicated and the seed strategy reported. Each replica is scored by deterministic objective metrics and by a replaceable vision analyst against the goal's axes and its required, optional and forbidden elements. The per-axis scores are aggregated by median, instability across replicas is flagged, and a batch in which some replicas failed still scores from the replicas that succeeded. Required and forbidden elements also yield an output check for each output and in aggregate, so a caller can treat a failed check as a constraint rather than read it off a blended score. Retained outputs of an earlier run can be scored again under the current goal without rendering. Standalone evaluation through `clo evaluate` reports the same scores in its results manifest, as numeric evidence only. Image workflows only.

## Attributable evidence

Beyond the primary metric optimus searches on, the evaluator produces evidence a reader can attribute, for each output and in aggregate: which output was evaluated (its identity in comfy-opt's output layout), which evaluator and version produced the score, which goal axis or element the score is for, and which evidence is missing, such as a failed replica, an unavailable analyst or an element the analyst could not judge. The evidence is structured fields and numbers, not prose, so it fits the numeric-only manifest seam. It is versioned from the start and changes additively.

## Ownership

The operator defines the objective upstream, in the goal spec and bindings that import-and-goal established. comfy-opt owns the evaluator's semantics, output identity, the output layout, `COMFY_OPT_RUN_ID`, reference binding, and the status and results manifest schemas. Optimus owns `clo evaluate` and `clo optimize`, adapter discovery and experiment history, and consumes only the evaluation result its adapter contract defines.

## Behavior

- **Seed replicas.** A run renders one surface configuration several times, four by default and configurable, varying only its seed inputs. A seed input is found by its name or by the node catalog's marking of it as a seed widget. Each is resolved by goal pin, then surface value, then a deterministic draw, so re-running reproduces the seeds. When no seed input varies, the run renders once. The manifest records each replica's seeds and the seed strategy.
- **Dedupe.** Replicas whose output files are byte-identical are scored once and the score is applied to each.
- **Partial batches.** A run in which some replicas failed and at least one output decoded is still comparable. The failed replicas keep their slots with their status, and the decoded and total counts are reported.
- **Objective metrics.** Each decoded output gets deterministic image measures (sharpness, brightness, contrast, clipping). They are evidence beside the axis scores and do not enter the blend.
- **Vision analyst.** A replaceable analyst scores each unique output on every goal axis from 0 to 1 and judges each goal element as present, absent or not judgeable. Its model runs on the endpoint the adapter selects for it, which defaults to the local vision model chosen in the feasibility spike. Its prose (rationales, issues, improvement pressure) describes observable media only, is retained beside the run's files, and never enters the manifest or the evaluation result.
- **Aggregation.** Each scored output's blend is the weighted sum of its axis scores. The run's blend is the median of those blends, and each axis's aggregate is the median of that axis. The spread of the blend across replicas, and an instability summary with a bimodality warning, are reported when at least two replicas were scored.
- **Output checks.** Each required element yields a check that it is present, and each forbidden element a check that it is absent. On each scored output a check is passed, failed, or unverified when the analyst could not judge it or could not run. Across outputs a check fails when it failed on any output, is unverified when it failed nowhere but lacked evidence somewhere, and passes otherwise. Checks are evidence: they do not change scores, comparability or the run's state.
- **Evaluation result.** The result optimus receives carries the blend, its spread, every axis aggregate, and counts of failed and unverified required checks as numbers. Its details name the run, the evaluator version, replica counts, the seed strategy, the instability summary and each check's aggregate status, and no prose.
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
- A required element detected on three outputs and absent on one has an aggregate check `failed`, and the result reports one failed required check; a forbidden element the analyst could not judge on any output is `unverified`.
- An unreachable or malformed analyst leaves the affected outputs `evaluator_failed_with_image`, records the missing evidence by kind, and the run fails with `evaluator_failed` only when nothing was scored.
- A run with no analyst endpoint configured still renders and stays comparable. Its outputs carry objective metrics and no scores, every check is unverified with the reason `analyst_not_configured`, and no blend or axis aggregate is reported.
- `comfy-opt rescore` on a completed run under a goal with a changed axis writes a new run whose manifest names the source, scores the changed axis, keeps the original output identities and seeds, and makes no ComfyUI call.
- Each analyst call writes one trust audit line naming role, endpoint, tier and outcome, and no content.

## Scope boundaries

Video segments and video scoring (feature 10), the output transform and audit log beyond the existing audit line (feature 9), the proposer check (feature 6), the multi-iteration clamped-seed warning (PRD story 17a, deferred to the port because it reads chain history whose shape the SDK loop changes), parallel replica submission, and an evaluator calibration check against reference media.

## Open questions

- Replica count and parallelism defaults, which need measurement on the engineer's machine.
- The shape of optimus's published evaluation result, and whether it carries constraint results natively. Until it does, failed and unverified check counts travel as numeric aggregates.
