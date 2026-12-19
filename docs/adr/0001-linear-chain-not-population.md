# Linear chain, not evolutionary population

Status: the decision stands. Its mentions of success and failure evaluators, a batch evaluator and a surface configuration describe an earlier optimus loop that no longer exists.

An earlier framing (in a now-retired `starter.md`) cast comfy-opt as an evolutionary system with populations, Pareto fronts, trait leaders, and per-axis winners feeding multiple parents. We are not building that. comfy-opt drives a single linear optimus chain: one parent per iteration, one surface configuration tested, one `EvaluationResult` committed.

The multi-axis information from that framing (rankings, trait leaders, recurring failures, diversity) survives as **diagnostic prose inside `EvaluationResult.details`** for the success/failure evaluators to read — not as alternative selection metrics. Optimus selects on `primary_metric` only.

Cross-chain exploration — running multiple optimus chains with different policies/surfaces and synthesizing across them — is the job of an orchestrating agent layer above optimus. It is out of scope for comfy-opt MVP.

## Why

- Optimus is a working tool with no population concept; building parallel-population search inside it is a quarter of work.
- Within one optimus iteration there is exactly one **Surface configuration**; "batch" means seed replicas of that one configuration, not distinct candidates. Pareto/trait-leader concepts only make sense across iterations or chains, not within one batch.
- The evaluator agents reading rich `details` recover most of the original multi-axis value without the mechanism cost.

## Consequences

- The cross-candidate `batch_evaluator` (rankings, Pareto front across distinct candidates) is retired. Concepts that survive across seed replicas — systemic-vs-stochastic failure detection, diversity-of-output across seeds — are kept inside `details`.
- The evolutionary framing should be read as descriptive of the *details payload*, not literal selection mechanics.
