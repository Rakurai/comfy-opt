# Test standards

These standards govern test design and validation for comfy-opt. Stack: pytest, with a `smoke` marker for tests that need real LLMs or a live ComfyUI.

## Judging a test

Assess a new or retained test by the invariant it protects, the consequence of failure, the credible regression path and the protection already present. Unique coverage alone does not earn a test its lifetime cost. Later contributors copy the nearest test, including a weak oracle or needless mocking, so write the example you want copied.

Name a plausible broken implementation and trace whether the assertions would still pass. A conversion checked only against its own inverse passes if both directions share the same mistake, so back it with an independently specified fixture (a hand-written API workflow for a known UI export). Likewise, do not assert that a Pydantic model accepts what it was generated from.

## Where to test

Test pure `core/` logic (goal parsing, workflow format, seeds, policy, objective metrics) directly, free of ComfyUI and LLM assumptions. Pure policy belongs at a cheap interface; do not stand up the adapter to test freeze or seed rules.

Substitute at established seams only:
- the `comfy_client` facade, with a fake ComfyUI HTTP fixture (recorded `/prompt`, `/object_info`, `/history/<id>` and output retrieval) covering success, graph rejection, runtime error and unreachable or timeout;
- the builder conversation boundary, with scripted responses and real platform hooks. Keep model calls out of tests that are not `smoke`;
- the vision-model HTTP client behind `ChatVisionAnalyst`, faked with httpx's mock transport.

Use the real local dependency when the claim is about it: PIL for objective metrics and image decoding, and git for proposal checks.

## Claims that must be pinned

These protect guarantees the system depends on and need an explicit test:
- `has_comparable_output` for each branch: accepted and decoded, rejected, runtime error, missing output, undecodable output, and a partial-replica success.
- Seeds: replica 1 submits the workflow's stored values, later replicas change only the seed inputs, a changed prompt keeps the seeds and an edited seed changes them, and a frozen input cannot be changed.
- Failures versus absence in the facade: a failed read never appears as an empty result.

## Not unit-tested

The analyst's prompt prose is validated through the smoke test and design iteration, not asserted. Test the machinery around it: the view the analyst is given, the response schema, and the validation and retry of its answers.

## Running and reporting

Tests run offline and need no secrets. Run no full test suite, locally or in GitHub checks. Run lint and type checks and only the named tests a change touches; after a failure rerun only what failed. A documentation-only change runs no tests. A `smoke` test runs only with the engineer's authorization and within the live-run limits the repository primer sets. When a test fails, diagnose across code, expectation and environment before touching it; skipping, quarantining or loosening a failing test can hide an unmet requirement. When an expectation was wrong, say why and how the requirement stays protected. Report which checks ran and which evidence was unavailable, separating "not run" from "failed".

A worker who disputes a designer's expectation preserves the failing test rather than editing it.
