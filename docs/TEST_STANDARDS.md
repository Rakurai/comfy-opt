# Test standards

These standards govern test design and validation for comfy-opt. They apply alongside `docs/CODE_STANDARDS.md`. Repository validation commands, the validation policy and the live-run limits are recorded in `docs/agents/workflow.md`. Stack: pytest, with a `smoke` marker for tests that need real LLMs or a live ComfyUI.

## Judging a test

Assess a new or retained test by the invariant it protects, the consequence of failure, the credible regression path and the protection already present. Unique coverage alone does not earn a test its lifetime cost. Later contributors copy the nearest test, including a weak oracle or needless mocking, so write the example you want copied.

Name a plausible broken implementation and trace whether the assertions would still pass. A UI→API→UI round trip passes if both directions share the same mistake, so back it with an independently specified fixture (a hand-written API workflow for a known UI export). Likewise, do not assert that a Pydantic model accepts what it was generated from.

## Where to test

Keep the pure modules (`goal_schema`, `workflow_format`, `decomposition`, `assembler`, `tuning_policy`, `objective_metrics`) free of ComfyUI, LLM and filesystem assumptions beyond reading fixtures, and test them directly. Pure policy belongs at a cheap interface; do not stand up the adapter to test precedence rules.

Substitute at established seams only:
- the `comfy_client` facade, with a fake ComfyUI HTTP fixture (recorded `/prompt`, `/object_info`, `/history/<id>` and output retrieval) covering success, graph rejection, runtime error and unreachable or timeout;
- the optimus LLM client boundary, mocked, per optimus's convention. Never make real LLM calls in routine tests;
- the vision-model HTTP client behind `ChatVisionAnalyst`, faked with httpx's mock transport.

Use the real local dependency when the claim is about it: ffmpeg and PIL for `frame_sampler` through the evaluator-pipeline integration test, and git for diff-based prechecks.

## Claims that must be pinned

The following protect guarantees the system depends on, and need an explicit test when the code lands:
- The Output transform's defensive merge. With a sidecar present and a mocked scrubber that returns arbitrary values, `repair_target`, `repair_direction` and `revise_direction` round-trip unchanged. With no sidecar, the transform is identity. A malformed scrubber result past retries raises and halts rather than abandons.
- `has_comparable_output` for each branch: accepted and decoded, rejected, runtime error, missing output, undecodable output, and a partial-replica success.
- Frozen-key and pinned-input precedence (goal pin over policy freeze over tunable), and the four mechanical precheck rules.
- The trust partition. Frontier-role inputs built from a goal with a sidecar contain no sidecar values.
- Failures versus absence in the facade: a failed read never appears as an empty result.

## Not unit-tested

Skill and prompt prose is validated through the smoke test and design iteration, not asserted. Test the composition machinery instead: system bracketing files appear verbatim regardless of user layers, layering precedence holds, and per-entry provenance is reported.

## Running and reporting

Routine runs are offline and need no secrets. A `smoke` test runs only within the live-run limits in `docs/agents/workflow.md`. When a test fails, diagnose across code, expectation and environment before touching it; skipping, quarantining or loosening a failing test can hide an unmet requirement. When an expectation was wrong, say why and how the requirement stays protected. Report which checks ran and which evidence was unavailable, separating "not run" from "failed".

Slice work follows the plugin's model: the designer writes red tests for the slice's behavioral requirements and implementation turns them green. A worker who disputes a designer's expectation preserves the failing test and takes the plugin's disputed-expectation route instead of editing it. Workers may add regression coverage and repair fixtures within their scope. Which checks must be green before a task, a slice or a feature PR merges is set by the validation policy in `docs/agents/workflow.md`.
