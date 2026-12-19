# Roadmap

As of 19 December 2026. The image milestone is one operation: start an empty project, create a workflow from words, change it, and see each try's images and score. See [product intent](intent.md) and the [story](stories/one-operation/story.md).

## Current work

No feature is active.

- **Merged.** [Feasibility](../spike-results/feasibility.md), [workflow conversion and goal](stories/import-and-goal/story.md), [standalone execution](stories/walking-skeleton/story.md), [image evaluation](stories/evaluator-pipeline/story.md), [SDK integration](stories/sdk-port/story.md) and [one operation](stories/one-operation/story.md) established rendering, replicas, output checks, the Optimus pairing and the single workflow file with one request. The [operator guide](operator-proof.md) is the live check.
- **Maintenance issues.** [#206](https://github.com/Rakurai/comfy-opt/issues/206) moves the Optimus pin to main. [#207](https://github.com/Rakurai/comfy-opt/issues/207) records the real reason an image is unscored. [#208](https://github.com/Rakurai/comfy-opt/issues/208) corrects two docstring citations.

## Unscheduled candidates

Neither is planned. Reopen one when an operator's failure or need names it.

- **Further graph checks.** Unsupported graph constructs on a real import, video when a suitable workflow exists, and more checks as failures warrant.
- **Calibration.** Score calibration and performance tuning.

## Open decisions

- The cost ceiling of a live smoke run (frontier deployments and the analyst endpoint).
- Ambiguous timeout diagnostics.
