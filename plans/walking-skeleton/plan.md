# Walking skeleton: slice plan

Canonical slice plan for this feature. Only slice 1 is agreed; later slices are tentative and do not authorize implementation. Issue links are added when slices are published.

| # | Slice | Outcome | Status |
| --- | --- | --- | --- |
| 1 | Facade onto the pinned surface | The facade drives `comfyui-mcp@0.52.208`. The node-catalog fixture is re-recorded from that release, the engineer's live smoke import passes, a fixed-seed submission settles the primer's unverified seed claim, and a live comparison of the server's `strip` conversion against comfy-opt's own is recorded. | Published as #36; design on branch `feature/walking-skeleton/slice-36` |
| 2 | Registration and standalone evaluation (tentative) | The adapter registers; a real optimus install loads the generated manifest and policy; an imported target passes the scaffold check; `clo evaluate` runs the assembler, a single-replica runner, reference uploads, comparable-output routing and the stub plugin evaluator, and writes the status file and results manifest. May split when designed. | Tentative |
| 3 | Optimization iteration (tentative) | One `clo optimize` iteration completes live with per-role endpoint selection, the role restriction in place, per-iteration failure routing and a committed result. | Tentative |

## Why this order

Slice 1 is the first live contact with ComfyUI and everything after depends on the facade, so it is small and settles the primer's unverified claims first. Slice 2 takes the lowest-seam path to a real run, with no git operations and no model roles, and delivers the manifest and status file a consumer needs first. Slice 3 adds the loop.

## Decisions carried into later slices

- Slice 2 decides whether import writes the plugin runner and plugin evaluator into a target or a separate step does; feature 2 wrote neither.
- Slice 3 decides how a target that shares a consumer's repository coexists with optimization worktrees and commits, and how attach-mode logs are bounded to an iteration.
- Slot-bound input holding is decided with the proposer check, not here.
- Slice 1 gives the facade only the calls its live checks need: submit a graph, wait for completion, and the server's `strip` conversion. It has no history read; the seed check reads ComfyUI's own `/history` record as its oracle, and slice 2 adds the runner's history and output reads. An exact class type that matches more nodes than the server's cap fails with `catalog_unresolved` instead of resolving by another route.
