# Slice plan: evaluator-pipeline

Spec: `plans/evaluator-pipeline/spec.md`. Feature branch `feature/evaluator-pipeline/main`. All five slices integrated. Whole-feature review pending.

1. **Seed replicas with the stub scorer** (E1–E6, E12, E15, E18). Merged: slice issue #76, PR #84 (`83b9074`). The contract check (#77) found that a result without the primary metric is accepted but can never count as improved, so slice 3 keeps unjudged evaluation to standalone `clo evaluate`. `clo evaluate` writes N replicas with resolved seeds, strategy, dedupe groups, partial batches and per-output blend medians with instability. Proves the replica path before any model call.
2. **Objective metrics and versioned evidence** (E7, E16, E17). Merged: slice issue #85, PR #89 (`970b654`). Metric names and definitions (`metrics-1`), the evaluator record and the missing-evidence kinds are in `docs/model.md`; a missing analyst key is a run-level reason for slice 3, not a per-output kind. Pillow floor raised to 10.3. Per-output metrics, evaluator components and missing-evidence records.
3. **Vision analyst** (E8–E11, E14). Real axis scores and element detections on the local endpoint; degraded, unjudged evaluation when no endpoint is configured; audit lines; the `docs/model.md` amendment. Merged #90 via #96 at `1444acb`. Live check #95 passed and consumed its authorization. See BLOCKED.md for the release gate.
4. **Output checks** (E13, E14). [#97](https://github.com/Rakurai/comfy-opt/issues/97) merged via #102 at `18702f2`. Per-output and aggregate checks, mapped into the result; ADR and glossary entry.
5. **Re-scoring** (E19). [#103](https://github.com/Rakurai/comfy-opt/issues/103) merged via #108 at `7fcb0dd`. `comfy-opt rescore` without ComfyUI.
