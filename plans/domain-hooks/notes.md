# Domain hooks notes

Unresolved reasoning. Approved behavior lives in `spec.md`.

## Evidence reader: the most exposed code in this feature

The PRD asks for as little custom code as possible and for verifying host and upstream facilities before keeping local evidence parsing. The reader is kept (lead, 2026-12-22) only for the three gaps in the spec: the four-way reference outcome, decode and dimensions, and escaping-path rejection.

**Removal condition.** Drop the reader and its tests if Optimus's agent-execution contract, or its runtime, provides the reference outcome, decode status and dimensions. Slice 2's design checks Optimus's current `main` first and records what it finds in the slice issue. If it finds any of the three provided, it returns that to the feature planner before building.

**Risk.** The writer of the X6 layout is the executor agent, built in feature 2. This feature's reader and `observe` are verified only against hand-built fixture directories and Optimus's fixtures. Whether the executor's real output matches is feature 2's acceptance. If feature 2's agents write a different layout, only the path convention changes, because the reader resolves references from `OutputRecord` rather than from a fixed tree.

## For the project planner and Optimus

- **File input destination.** Optimus's contract says `destination` is a path in the tree and that a `directory` input keeps each file's base name. It does not say what a `file` input's destination means. This feature declares `ui-export` as a directory. If Optimus intends the file's own path, the declaration changes to `ui-export/<name>`. Needs an answer before integration, not before this feature's slices.
- **`environment.hooks` vocabulary.** The only hook that fits `COMFYUI_URL` today is `execute`. Under agent execution the variable reaches the MCP server's environment instead. Feature 2 should re-attribute it.

## Dropped from the cutover code

Derived image metrics (B3 defers them), `sample_seed` (needs a rubric first), the cutover Check's catalog queries (K1: no live query), and the `comfy-opt import` hint in the UI-export objection (V1 supersedes it).
