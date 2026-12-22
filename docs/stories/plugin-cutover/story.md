# The plugin cutover

## Outcome

Optimus's `clo change`, `clo optimize` and `clo run` work on a ComfyUI project through a comfy-opt plugin that meets [the PRD](../../PRD.md). An operator can change a workflow in words, search for a better one under a goal, or render a revision and look at its outputs, with Optimus governing the process and comfy-opt supplying the ComfyUI expertise.

## Behavior

- Optimus loads comfy-opt as a plugin and calls every required hook (H1 to H8) against a real ComfyUI: describe, guidance for the proposer, builder and evaluator, check, execute, observe and local evidence.
- The supported optional hooks (discover, sampling control, analyze, reuse, cancel) work, and incremental results arrive as a late slice.
- A rubric of typed questions replaces `goal.yaml`. Optimus computes summaries and evaluates target conditions. comfy-opt ranks, blends and aggregates nothing.
- A request carries a sample count and may continue the sequence of an earlier revision (X3, X4). Seeds follow the PRD's derivation (X2).
- `comfy-opt import` stays the way a project's workflow is created. The scaffold probe is dropped.
- The port is one cutover. No earlier record, layout or adapter format is read.

## Acceptance criteria

1. Each requirement of the PRD that the plugin contract names (H1 to H15, W1 to W3, K1, X1 to X7, B1 to B6, F1 to F4, D1 to D5, V1) holds at the behavior and acceptance its row states, tested offline against fakes.
2. The PRD's scenarios X-A1 to X-A12 pass. The scenarios that establish image quality run live against the operator's ComfyUI under the primer's smoke-test limits.
3. `clo run` renders a sample on a ComfyUI project and returns a typed execution result with evidence references. This waits on Optimus's `clo run`.
4. The retired modules and tests (`evaluator.py`, goal and output-check modules, `has_comparable_output`) are gone, and the Optimus pin is on a commit that carries the plugin interface.
5. `architecture.md`, `model.md`, `operator-proof.md`, the README, the standards that name the retired contract and the role guidance in `src/comfy_opt/skills/` describe the ported code.

## Scope boundaries

- Role guidance content beyond a minimal base for every role waits for Optimus's first comparison (E1), as does `extend_guidance`.
- Product limits belong to Optimus.
- Further graph checks and observer calibration are not planned.

## Open questions

PRD Q1, Q3, Q5, Q7 and Q8 are open and are tested at the PRD's recommendations. Whether the pinned `comfyui-mcp` server offers a queue interrupt for `cancel` (H15) is unverified and resolves in the first slice that touches the facade.
