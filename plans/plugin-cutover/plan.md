# Plugin cutover slice plan

Later slices are tentative until the preceding one merges.

| # | Slice | Outcome | Status |
|---|---|---|---|
| 1 | A loadable plugin that executes one sample | comfy-opt satisfies Optimus's `DomainPlugin` protocol. `describe`, `check` and `execute` for one sample against a fake ComfyUI return typed results with evidence references (H1, H4, H5, H8, K1, X1, X6). A minimal base guidance text per role and the empty-rubric `observe` record (B2) make the protocol complete. The pin moves to the interface commit. | Merged (#217, PR #224) |
| 2 | Observe | The rubric's `run` questions answered with availability (H6, B1, B3, B6). `run` questions replace the `unsupported_rubric` refusal; `vlm` questions still refuse until slice 5. | Merged (#225, PR #228) |
| 3 | Sampling and seeds | Sample count, continuing the sequence and `single_realization` (H11, X2 to X4). Carry from slice 2: add the seed measurement and sample-scope answers (PRD B3 lists seeds as a `run` fact). | Merged (#229, PR #233) |
| 4 | Failure facts and bounded work | Failure facts, fault scope, limits, cancel and serialized submission (F1 to F4, X7, H15). Includes confirming the queue interrupt. Carry from slice 1's review: classify a non-success run status such as a timeout as infrastructure, raise `no_usable_output` when every slot is undecodable, and cover the rejected-graph, runtime-node-error and all-undecodable paths with tests. Also carry from slice 3: after a rejected graph or an unreachable ComfyUI the unrun samples' slots stay `missing` with no per-slot facts; settle whether that stands. | Next |
| 5 | Observer | `analyze` and reuse (H13, H14, B4, B5). | Tentative |
| 6 | Guidance and discovery | Minimal base guidance for every role and `discover` (H2, H3, H7, H9, D1 to D5). | Tentative |
| 7 | Retire the old adapter | Remove retired modules and tests, drop the scaffold probe, check scenarios X-A1 to X-A12. | Tentative |
| 8 | Incremental results | `execute_incrementally` (H12). | Tentative |
| 9 | Documentation | Rewrite architecture, model, operator proof, README, standards and skills guidance. | Tentative |
