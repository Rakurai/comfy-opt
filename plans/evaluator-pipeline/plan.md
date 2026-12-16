# Slice plan: evaluator-pipeline

Spec: `plans/evaluator-pipeline/spec.md`. Feature branch `feature/evaluator-pipeline/main`. Later slices are tentative.

1. **Seed replicas with the stub scorer** (E1–E6, E12, E15, E18). `clo evaluate` writes N replicas with resolved seeds, strategy, dedupe groups, partial batches and per-output blend medians with instability. Proves the replica path before any model call.
2. **Objective metrics and versioned evidence** (E7, E16, E17). Per-output metrics, evaluator components and missing-evidence records.
3. **Vision analyst** (E8–E11, E14). Real axis scores and element detections on the local endpoint; endpoint refusal; audit lines. Needs one authorized live run.
4. **Output checks** (E13, E14). Per-output and aggregate checks, mapped into the result; ADR and glossary entry.
5. **Re-scoring** (E19). `comfy-opt rescore` without ComfyUI.
