# Slice plan: import-and-goal

Feature branch `feature/import-and-goal/main`. Specification: `plans/import-and-goal/spec.md`. Later slices are tentative until the active slice merges.

| # | Slice | Outcome | Status |
| --- | --- | --- | --- |
| 1 | Package and import core | `comfy-opt import` converts a UI workflow (node catalog from a fake in tests, from live ComfyUI via the facade in use) into a committed target holding `source.json` and `template.json`; package, tooling and CLI contract exist. | Next |
| 2 | Decomposition | Surfaces grouped into files with one-node-one-file; manifest and policy written; `comfy-opt decompose` refreshes. | Tentative |
| 3 | Goal and trust partition | Goal loader with normalized weights and extra context; sidecar-backed trusted partition; gitignore defaults. | Tentative |
| 4 | Pins, freezes and checks | Tunability precedence at key granularity; import-time checks reported scaffold-then-warn. | Tentative |
| 5 | Input slots, bindings and setup brief | Slots declared in the goal, bindings loaded and validated, setup brief written by import. | Tentative |
