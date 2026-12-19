# Roadmap

As of 19 December 2026. The image milestone is one operation: start an empty project, create a workflow from words, change it, and see each try's images and score. See [product intent](intent.md) and the [story](stories/one-operation/story.md).

## Current work

- **Merged.** [Feasibility](../spike-results/feasibility.md), [workflow conversion and goal](stories/import-and-goal/story.md), [standalone execution](stories/walking-skeleton/story.md), [image evaluation](stories/evaluator-pipeline/story.md) and [SDK integration](stories/sdk-port/story.md) established rendering, replicas, output checks and the Optimus pairing.
- **In progress.** [One operation](stories/one-operation/story.md): one workflow file, seeds taken from the workflow, settings in the policy, a builder told what is installed, and adoption of the Optimus release that provides `clo start`, `--branch` runs and `--file`. The [operator guide](operator-proof.md) is the live check.

## Later

- **Export.** Build a fresh UI workflow from a chosen version, reusing layout where possible and verifying that it reopens with an equivalent graph.
- **Further graph checks.** Unsupported graph constructs on a real import, video when a suitable workflow exists, and more checks as failures warrant.
- **Calibration.** Score calibration and performance tuning.

## Open decisions

- The cost ceiling of a live smoke run (frontier deployments and the analyst endpoint).
- Ambiguous timeout diagnostics.
