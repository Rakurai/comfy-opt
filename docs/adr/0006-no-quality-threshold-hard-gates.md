# No quality-threshold hard gates

Status: the decision stands. Its mentions of a router, a failure evaluator, a planner and fixed score axes describe an earlier optimus loop.

An earlier framing proposed hard quality gates — missing primary subject, forbidden content present, minimum semantic alignment, minimum temporal consistency, etc. — failures of any of which would zero out fitness or veto the result.

We reject the quality-threshold gates. The router-side question is **"do we have comparable output?"** — not "is the output good enough?" comfy-opt's `has_comparable_output(runner_output) -> bool` returns `True` whenever ComfyUI accepted the workflow, queue ran to completion, and all expected artifacts exist and decode cleanly; quality — even very low quality — yields a `True` here and a corresponding `success` commit. Low-fitness `success` commits remain available to the planner and memory.

Subject presence and forbidden-element presence are continuous signals that already feed `semantic_alignment` and `forbidden_elements` axis scores inside the plugin evaluator. Forcing them through a binary threshold would discard gradient information.

There is no built-in concept of constraint thresholds anywhere in optimus. The comparable/non-comparable signal lives only in `has_comparable_output`.

## Why

- Hiding low-fitness results from the planner destroys learning signal. The planner learns more from "we tried CFG=12 and got semantic_alignment 0.15, committed as `success`" than from a hidden discard.
- Optimus's `derive_best_experiment` already filters on `outcome == "success"`; non-comparable results (router → failure evaluator → `revise` or `abandoned`) are structurally unselectable as parents regardless of any quality dimension. Quality thresholds add nothing optimus needs.
- Numeric thresholds (`minimum_temporal_consistency >= 0.3`) drift between runs and between users; they encode opinion as system contract.

## Consequences

- The categorical failure modes recorded on the runner's output (`docs/model.md` owns the phases) are small and mechanical, and serve the failure evaluator's repair-vs-revise judgment.
- All output-space critique (issues, positive traits, improvement pressures) lives in the **plugin evaluator**'s `EvaluationResult.details` regardless of fitness — which the **success evaluator** then summarizes into the commit envelope.
- A future reader looking for hard quality gates should be redirected here — there are none, by design.

ADR-0019 amends these consequences: required-element and forbidden-element outcomes are exposed as output checks, which are evidence and never a gate.
