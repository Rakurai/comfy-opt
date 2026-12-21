# Roadmap

As of 21 December 2026. The image milestone is one operation: start an empty project, create a workflow from words, change it, and see each try's images and score. See [product intent](intent.md) and the [story](stories/one-operation/story.md).

## Current work

No feature is active.

- **Merged.** [Feasibility](../spike-results/feasibility.md), [workflow conversion and goal](stories/import-and-goal/story.md), [standalone execution](stories/walking-skeleton/story.md), [image evaluation](stories/evaluator-pipeline/story.md), [SDK integration](stories/sdk-port/story.md) and [one operation](stories/one-operation/story.md) established rendering, replicas, output checks, the Optimus pairing and the single workflow file with one request. The [operator guide](operator-proof.md) is the live check.
- **Maintenance, in review.** [#206](https://github.com/Rakurai/comfy-opt/issues/206) moves the Optimus pin to main ([PR 212](https://github.com/Rakurai/comfy-opt/pull/212)). [#207](https://github.com/Rakurai/comfy-opt/issues/207) records the real reason an image is unscored ([PR 213](https://github.com/Rakurai/comfy-opt/pull/213)). [#208](https://github.com/Rakurai/comfy-opt/issues/208) corrects two docstring citations ([PR 211](https://github.com/Rakurai/comfy-opt/pull/211)). The README quickstart fix is [PR 210](https://github.com/Rakurai/comfy-opt/pull/210).

## Next features, in priority order

From a hands-on test on 21 December 2026, callers need these. None is started and none has a story yet. The order follows the read-only research of main at `9b410e6`: cost to build, and what each needs from Optimus.

1. **Image count per request.** A caller sets how many images one request renders: four by default, one for a quick preview. Today the count is `platform_policy.seed_replicas` in the policy file, already defaulting to four and allowing one, so only the request channel is missing. A per-request policy file already works without code. Start here: it is the smallest and independent of the others. It needs a decision on the channel, which may need an Optimus request field (see open decisions).
2. **Machine-readable request schema.** A UI generates request forms from the check and objective schema. The platform policy and platform config are Pydantic models with types, ranges and defaults, but nothing exports them as JSON Schema, and the goal has no exported schema. The first capability is exporting what is already typed. It can run beside item 1, and item 3 extends it.
3. **Objectives.** An exploration may maximize or minimize a metric, not only report checks. Today `direction` appears only in the example policy and no comfy-opt code reads it. `primary_metric` is a string that is not validated. Objective metrics never enter the blend, and checks are evidence, not gates ([ADR 0006](adr/0006-no-quality-threshold-hard-gates.md), [ADR 0019](adr/0019-output-checks-are-evidence-not-gates.md)). It needs an owner decision on direction and on which metrics may be objectives before a story.
4. **Score more images for an existing commit.** Each image's score depends only on that image and the goal, so only new images are scored and the group aggregate is recomputed. Scores are already stored per output and the aggregates are pure functions of them, but nothing reloads a prior manifest. The runner has no replica offset, a run directory is never reused, and a commit's score is recorded once through Optimus. It is the largest change and depends on item 1's channel and on the Optimus questions below.

Items 1 and 2 can start together. Item 3 waits for its decision and for the schema in item 2. Item 4 waits for the Optimus answer.

## Unscheduled candidates

Neither is planned. Reopen one when an operator's failure or need names it.

- **Further graph checks.** Unsupported graph constructs on a real import, video when a suitable workflow exists, and more checks as failures warrant.
- **Calibration.** Score calibration and performance tuning.

## Open decisions

- Whether Optimus carries a per-request field to comfy-opt, or the count travels as a policy file or an environment variable. Brings item 1 into planning.
- Whether Optimus can attach further evidence to an existing commit and revise its recorded score, and whether it validates `direction` or `primary_metric`. Settles items 3 and 4 and needs a `For the project planner:` finding from the cross-repository coordinator.
- Whether maximize and minimize objectives fit ADR 0006 and ADR 0019, or need a superseding decision. Brings item 3 into planning.
- The cost ceiling of a live smoke run (frontier deployments and the analyst endpoint).
- Ambiguous timeout diagnostics.
