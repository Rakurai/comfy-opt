# Walking skeleton: slice plan

Canonical slice plan for this feature. All four slices are agreed. Issue links are added when slices are published.

| # | Slice | Outcome | Status |
| --- | --- | --- | --- |
| 1 | Facade onto the pinned surface | The facade drives `comfyui-mcp@0.52.208`. The node-catalog fixture is re-recorded from that release, the engineer's live smoke import passes, a fixed-seed submission settles the primer's unverified seed claim, and a live comparison of the server's `strip` conversion against comfy-opt's own is recorded. | Merged into the feature branch (#36, PR #40). Offline work done; the engineer's live task #39 is open and keeps #36 open |
| 2 | Registration and scaffold check | The adapter registers under `clo.platforms`; a real optimus install loads the generated manifest and policy; an imported target passes the scaffold check, failing fast when ComfyUI is unreachable. | Designed; tasks published |
| 3 | Standalone evaluation | `clo evaluate` runs the assembler with trusted-reference substitution, a single-replica runner, reference uploads, comparable-output routing and the stub plugin evaluator, and writes the status file and results manifest. | Merged into the feature branch (#48, PR #57). Offline work done; the engineer's live check #55 is open and keeps #48 open |
| 4 | Optimization iteration | One `clo optimize` iteration completes live with per-role endpoint selection, the role restriction in place, per-iteration failure routing and a committed result. | Designed (#58); tasks published |

## Why this order

Slice 1 is the first live contact with ComfyUI and everything after depends on the facade, so it is small and settles the primer's unverified claims first. Slice 2 makes the adapter real to optimus before any run exists. Slice 3 takes the lowest-seam path to a real run, with no git operations and no model roles, and delivers the manifest and status file a consumer needs first. Slice 4 adds the loop.

## Decisions carried into later slices

- Slice 2 settled that the plugin runner and plugin evaluator are adapter modules and import writes no scripts; slice 3 builds them as `comfy_opt.runner` and `comfy_opt.evaluator`.
- Slice 4 decided, in `docs/architecture.md` and `docs/model.md`, that a target sharing a consumer's repository must be clean at chain start with the output directory ignored, and that attach-mode logs are windowed by content around the run, with absence recorded as `None`.
- Slot-bound input holding is decided with the proposer check, not here.
- Slice 1 gives the facade only the calls its live checks need: submit a graph, wait for completion, and the server's `strip` conversion. It has no history read; the seed check reads ComfyUI's own `/history` record as its oracle, and slice 3 adds the runner's history and output reads. An exact class type that matches more nodes than the server's cap fails with `catalog_unresolved` instead of resolving by another route.
