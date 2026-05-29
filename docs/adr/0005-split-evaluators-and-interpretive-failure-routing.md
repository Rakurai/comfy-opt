# Split evaluators and interpretive failure routing

The single `failure_analyst` role in pre-revision optimus is split into two LLM agent roles selected by a deterministic router on `adapter.has_comparable_output(runner_output)`:

- **Success evaluator** (`has_comparable_output == True`): reads the **plugin evaluator**'s `EvaluationResult` (per-axis scores, per-segment scores, detected elements, etc.) plus prior history. Produces the commit envelope describing axis-level strengths, weaknesses, and traits to preserve. Outcome: `success`.
- **Failure evaluator** (`has_comparable_output == False`): reads ComfyUI rejection messages, runtime logs, missing-output evidence, and partial artifacts. Produces structured analysis **with a routing decision** (`repair_target`).

Naming reflects the two-stage evaluation chain established by the optimus revision: the **plugin evaluator** (`evaluator.py`) is deterministic and emits structured insight; the **agent evaluator** (success or failure) is the LLM stage that produces the commit envelope. The two-script plugin contract (`runner.py` + `evaluator.py`) mirrors the agent split.

The failure evaluator's `repair_target` is the **single discriminator** between two failure paths:

- `"repair"` → loop back to proposer with the original plan + repair direction. **No commit.** Bounded by `policy.stop_conditions.repair_attempts_cap` (default 3); on burnout the iteration becomes `Abandoned("repair-burnout")` with a marker commit (`CLO-Outcome: abandoned`).
- `"revise"` → commit with `CLO-Outcome: revise`. The negative result is real evidence (e.g. "cfg=20 hits OOM") and feeds the next iteration's planner via memory and history.

The judgment is **interpretive**, not mechanical. ComfyUI's accept/reject signal is one input the evaluator reads — not the discriminator. The same evaluator that handled "ComfyUI rejected the workflow" might call `repair` (proposer miswired a connection) or `revise` (planner picked an incompatible model + sampler combo and the proposer wired it correctly per the plan).

Success evaluator and failure evaluator produce a shared commit-envelope shape (with outcome-specific extensions) so downstream commit code is uniform. The planner runs **once per iteration at the start** in the revised optimus, not at the tail; the evaluators produce the commit envelope directly.

## Why

- The pre-revision `failure_analyst` ran every iteration including successes; it conflated "diagnose this failure" with "interpret this prior result." Two genuinely different jobs, different inputs, different output needs.
- A mechanical seam (e.g. "ComfyUI accepted = commit") cuts wrong in both directions: missing-model errors look like execution but should be repair; fp16/fp32 mismatches look like rejection but are real hypothesis-level negative results.
- Hiding low-fitness committed results from the planner destroys learning signal (see ADR-0006).

## Consequences

- New optimus message types for the two evaluator outputs (shared shape with a discriminator); the run loop receives an `IterationOutcome` discriminated union (`Committed[success|revise]` | `Abandoned`).
- The proposer reuses its agent for repair attempts; a `RepairContextProvider` injects the original plan, the repair direction, and prior failed repair attempts. Same agent, different mode framed by injected context.
- Memory summarizer runs after every commit on all three outcomes (`success`, `revise`, `abandoned`) with role-specific context providers per outcome. comfy-opt contributes a prompt addendum so the summarizer extracts ComfyUI-flavored lessons (axis-level evidence, failure patterns, surface-yaml editing pitfalls).
