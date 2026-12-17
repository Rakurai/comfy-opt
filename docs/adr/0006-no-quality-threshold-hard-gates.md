# No quality-threshold hard gates

*Historical examples.* The rejection of quality thresholds stands. ADR-0012 supersedes the failure names below. The runner records execution phases. ADR-0018 treats analyst unavailability as missing evidence and ADR-0019 preserves output checks as evidence. The output transform remains a proposal.

An earlier framing proposed hard quality gates — missing primary subject, forbidden content present, minimum semantic alignment, minimum temporal consistency, etc. — failures of any of which would zero out fitness or veto the result.

We reject the quality-threshold gates. The router-side question is **"do we have comparable output?"** — not "is the output good enough?" comfy-opt's `has_comparable_output(runner_output) -> bool` returns `True` whenever ComfyUI accepted the workflow, queue ran to completion, and all expected artifacts exist and decode cleanly; quality — even very low quality — yields a `True` here and a corresponding `success` commit. Low-fitness `success` commits remain available to the planner and memory.

Subject presence and forbidden-element presence are continuous signals that already feed `semantic_alignment` and `forbidden_elements` axis scores inside the plugin evaluator. Forcing them through a binary threshold would discard gradient information.

There is no built-in concept of constraint thresholds anywhere in optimus. The comparable/non-comparable signal lives only in `has_comparable_output`.

## Why

- Hiding low-fitness results from the planner destroys learning signal. The planner learns more from "we tried CFG=12 and got semantic_alignment 0.15, committed as `success`" than from a hidden discard.
- Optimus's `derive_best_experiment` already filters on `outcome == "success"`; non-comparable results (router → failure evaluator → `revise` or `abandoned`) are structurally unselectable as parents regardless of any quality dimension. Quality thresholds add nothing optimus needs.
- Numeric thresholds (`minimum_temporal_consistency >= 0.3`) drift between runs and between users; they encode opinion as system contract.

## Consequences

- The set of categorical failure modes (surfaced in `RunnerOutput`/diagnostics, read by the failure evaluator and the planner) is small and mechanical: `comfyui_unreachable`, `comfyui_rejected`, `comfyui_runtime_error`, `comfyui_timeout`, `output_missing`, `output_undecodable`, `evaluator_pipeline_error`, `vlm_error`. Categorical, finite, useful for the failure evaluator's repair-vs-revise judgment. Output-transform failure is not in this set — it runs at `post_process`, after the runner and the router, so it cannot appear in `RunnerOutput`; it Halts the chain (ADR-0007).
- All output-space critique (issues, positive traits, improvement pressures) lives in the **plugin evaluator**'s `EvaluationResult.details` regardless of fitness — which the **success evaluator** then summarizes into the commit envelope.
- A future reader looking for hard quality gates should be redirected here — there are none, by design.

ADR-0019 amends these consequences: required-element and forbidden-element outcomes are exposed as output checks, which are evidence and never a gate.
