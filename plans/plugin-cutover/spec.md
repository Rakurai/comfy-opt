# Plugin cutover specification

## Source

- Story: [`docs/stories/plugin-cutover/story.md`](../../docs/stories/plugin-cutover/story.md), approved by the lead on 2026-12-22.
- Requirements: [`docs/PRD.md`](../../docs/PRD.md). The PRD's IDs (H, W, K, X, B, F, D, V) and scenarios X-A1 to X-A12 are the acceptance reference. Optimus's plugin contract outranks it.
- Route and handoffs: [`docs/roadmap.md`](../../docs/roadmap.md).

## Context

- Feature branch: `feature/plugin-cutover/main`, from `main` at `f20cd28`. Worktree: `.claude/worktrees/feature-plugin-cutover`, created by the workflow.
- Optimus plugin interface types: `src/clo/models/plugin.py` on Optimus `main` at `6c0f883` (PR 274). The pin moves on this branch only, to a commit that carries the interface. `clo run` is not yet available, so work needing it waits.
- Slice plan: [`plan.md`](plan.md). At completion it is retained at `docs/stories/plugin-cutover/plan.md`.

## Scope

Everything in the story. One coordinated cutover with no dual support and no reading of earlier records, layouts or adapter formats.

- The runner, facade, importer, Check logic and objective measures survive and are adapted.
- `evaluator.py`, the goal and output-check modules and `has_comparable_output` retire with the tests that track them.
- Incremental results (H12) and the documentation rewrites are late slices.

## Constraints

- Validation follows the primer: tasks run `make check-fast` and only named tests, and tests run offline against fakes. Live smoke tests follow the primer's limits.
- Do not edit sibling checkouts. An Optimus contract gap goes in a `For the project planner:` comment on the active issue.
- Open PRD questions are tested at the PRD's recommendations.
- Guidance holds only advice (D1) and ships as markdown in the package (D5).
