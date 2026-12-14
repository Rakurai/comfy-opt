# Slice plan: import-and-goal

Feature branch `feature/import-and-goal/main`. Specification: `plans/import-and-goal/spec.md`. Later slices are tentative until the active slice merges.

| # | Slice | Outcome | Status |
| --- | --- | --- | --- |
| 1 | Package and import core | `comfy-opt import` converts a UI workflow (node catalog from a fake in tests, from live ComfyUI via the facade in use) into a committed target holding `source.json` and `template.json`; package, tooling and CLI contract exist. | Merged (PR #8, `d29ffd9`; issue #2). The live smoke import, run by the engineer, still validates the assumed catalog shape. |
| 2 | Decomposition | Surfaces grouped into files with one-node-one-file; manifest and policy written; `comfy-opt decompose` refreshes. Carries slice 1's open items: a catch-all that turns an unexpected conversion error (dangling link id, malformed `links` entry) into the structured CLI error, and a closed error-code set owned by code. | Merged (PR #16, `e79db4d`; issue #9). Manifest and policy are unchecked against a real optimus install; confirm they load when `clo` is available. |
| 3 | Goal and trust partition | Goal loader with normalized weights and extra context; sidecar-backed trusted partition; gitignore defaults. | Merged (PR #21, `644cc08`; issue #17). Element names are non-trusted labels; the lead is asked to confirm. |
| 4 | Pins, freezes and checks | Tunability precedence at key granularity; import-time checks reported scaffold-then-warn. Carries slice 3's open item: report a trusted pin that has no value because no sidecar supplies it. | Merged (PR #28, `ea3f0b3`; issue #22). Freeze shape and policy loading are unchecked against a real optimus install. |
| 5 | Input slots, bindings and setup brief | Slots declared in the goal, bindings loaded and validated, setup brief written by import. | Next (issue #29) |
