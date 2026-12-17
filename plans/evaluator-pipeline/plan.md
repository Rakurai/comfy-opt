# Slice plan: evaluator-pipeline

Spec: `plans/evaluator-pipeline/spec.md`. Feature branch `feature/evaluator-pipeline/main`. Later slices are tentative.

1. **Seed replicas with the stub scorer** (E1–E6, E12, E15, E18). Merged: slice issue #76, PR #84 (`83b9074`). The contract check (#77) found that a result without the primary metric is accepted but can never count as improved, so slice 3 keeps unjudged evaluation to standalone `clo evaluate`. `clo evaluate` writes N replicas with resolved seeds, strategy, dedupe groups, partial batches and per-output blend medians with instability. Proves the replica path before any model call.
2. **Objective metrics and versioned evidence** (E7, E16, E17). Per-output metrics, evaluator components and missing-evidence records.
3. **Vision analyst** (E8–E11, E14). Real axis scores and element detections on the local endpoint; degraded, unjudged evaluation when no endpoint is configured; audit lines; the `docs/model.md` amendment. One live run is authorized by the lead (2026-12-16); any further live run needs its own authorization.
4. **Output checks** (E13, E14). Per-output and aggregate checks, mapped into the result; ADR and glossary entry.
5. **Re-scoring** (E19). `comfy-opt rescore` without ComfyUI.
