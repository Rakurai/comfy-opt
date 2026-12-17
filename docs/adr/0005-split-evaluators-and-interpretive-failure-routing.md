# Split evaluators and interpretive failure routing

The comfy-opt iteration uses two LLM agent roles selected by a deterministic router on `adapter.has_comparable_output(runner_output)`:

- **Success evaluator** (`has_comparable_output == True`): reads the **plugin evaluator**'s `EvaluationResult` (per-axis scores, per-segment scores, detected elements, etc.) plus prior history. Produces optimus's `SuccessAnalysis` (`lesson` + `success_summary` prose — ADR-0016); axis-level strengths/weaknesses/preservation are prompt-shaped prose + `details`, not typed fields. Outcome: `success`.
- **Failure evaluator** (`has_comparable_output == False`): reads ComfyUI rejection messages, runtime logs, missing-output evidence, and partial artifacts. Produces structured analysis **with a routing decision** (`repair_target`).

Naming reflects the two-stage evaluation chain: the **plugin evaluator** (`evaluator.py`) combines deterministic measurements with model judgments and emits structured insight; the **agent evaluator** (success or failure) is the LLM stage that produces the commit envelope. The two-script plugin contract (`runner.py` + `evaluator.py`) mirrors the agent split. *Superseded by ADR-0017:* the runner and evaluator are adapter modules, not scripts in a target; the two stages and the agent split are unchanged.

The failure evaluator's `repair_target` is the **single discriminator** between two failure paths:

- `"repair"` → loop back to proposer with the original plan + repair direction. **No commit.** Bounded by `policy.stop_conditions.repair_attempts_cap` (default 3); on burnout the iteration becomes `Abandoned("repair_burnout")` with a marker commit (`CLO-Outcome: abandoned`).
- `"revise"` → commit with `CLO-Outcome: revise`. The negative result is real evidence (e.g. "cfg=20 hits OOM") and feeds the next iteration's planner via chain history.

The judgment is **interpretive**, not mechanical. ComfyUI's accept/reject signal is one input the evaluator reads — not the discriminator. The same evaluator that handled "ComfyUI rejected the workflow" might call `repair` (proposer miswired a connection) or `revise` (planner picked an incompatible model + sampler combo and the proposer wired it correctly per the plan).

Success and failure evaluators each emit their own optimus-owned schema (`SuccessAnalysis` / `FailureAnalysis`); the framework builds the commit envelope from those plus metrics (ADR-0016) — comfy-opt does not define an envelope shape. The planner runs **once per iteration at the start**.

The planner ingests the prior iteration's terminal at iteration start: `prior_terminal: IterationTerminal | None` arrives on `IterationInput`, alongside chain history accessible through the framework's history accessor. Memory is the planner's own concern (per ADR-0011) — there is no separate post-commit summarization step.

## Why

- A single failure_analyst that ran every iteration including successes conflated "diagnose this failure" with "interpret this prior result." Two genuinely different jobs, different inputs, different output needs.
- A mechanical seam (e.g. "ComfyUI accepted = commit") cuts wrong in both directions: missing-model errors look like execution but should be repair; fp16/fp32 mismatches look like rejection but are real hypothesis-level negative results.
- Hiding low-fitness committed results from the planner destroys learning signal (see ADR-0006).
- Memory belongs to the planner: it is the only role that needs cross-iteration recall, and ingest-at-iteration-start is the natural agent shape (read what just happened, then plan).

## Consequences

- Two distinct framework message types for the evaluator outputs (shared shape with a discriminator); the run loop receives an `IterationOutcome` discriminated union (`Committed[success|revise]` | `Abandoned`).
- The proposer reuses its agent for repair attempts; a `RepairContextProvider` injects the original plan, the repair direction, and prior failed repair attempts. Same agent, different mode framed by injected context.
- comfy-opt's planner prompt addendum directs the planner to render `prior_terminal` and chain history into prompt-ready form for its own reasoning. ComfyUI-flavored extraction guidance (axis-level evidence, failure patterns, surface-yaml editing pitfalls) lives in that addendum.
