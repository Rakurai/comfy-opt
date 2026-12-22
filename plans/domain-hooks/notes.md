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

## Slice 2 held: Optimus no longer calls `observe` under agent execution (found 2026-12-22)

Optimus `main` moved past the `073c60e` pin (merge `1653823`, feature `agent-contract`). Its plugin contract now has two execution modes. `hook` keeps `execute` and `observe`. Under `agent`, which is comfy-opt's direction, `observe` is "not a plugin call": the plugin implements `verify` (host call record against retained files), and an observer Optimus commissions answers `vlm` questions. The contract says nothing about who answers `run`-source questions (decode status, dimensions, digest, sample count) under `agent`. The new description fields are `execution` and `equipment`; slice 1's description reads as the default `hook` mode, which is consistent at the `073c60e` pin.

Consequences for slice 2 as planned (`observe` plus the evidence reader):
- `observe` would serve a mode comfy-opt does not intend to run in, and nothing would call it.
- The reader's value depends on who answers `run` questions. If Optimus or `verify` does, the reader may be redundant, which is the removal condition above. The contract does not settle it.
- The story's `run` answers, empty-rubric records and reference outcomes (AC 1 for B1 to B3, B6 and X6) cannot be tested through a hook Optimus never calls.

Options returned to the lead: (A) build slice 2 as planned against the `hook` interface at the current pin; (B) end the feature after slice 1 and amend the story, moving `run` answers and the reader to feature 2 once Optimus says who answers `run` questions under `agent`; (C) hold until Optimus clarifies. Recommendation: B.

For the project planner: ask Optimus who answers `run`-source questions under `agent` execution and whether a plugin supplies measurement code or only `verify`. The PRD (B1 to B3, B6, X6) and roadmap feature 1 and 2 text assume the plugin answers them.
