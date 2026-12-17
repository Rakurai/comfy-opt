# The visual analyst owns its model client and reports failure as evidence

## Context

Earlier decisions placed the visual analyst's model call on optimus's `typed_call` primitive and treated an unavailable vision endpoint as a transient failure that halts the chain (ADR-0002, ADR-0011, ADR-0012, ADR-0014, ADR-0015). Optimus's SDK-native loop retires `typed_call`, the role runner and the per-call `Endpoint` value, so a call built on them would be rebuilt when comfy-opt ports to that loop. The evaluator-pipeline feature also had to decide what a standalone `clo evaluate` does when no analyst endpoint is configured: the proven baseline evaluates a workflow with no `role_endpoints` at all. Optimus accepts an evaluation result without its primary metric but never counts it as improved.

## Decision

The visual analyst calls an OpenAI-compatible chat endpoint through a comfy-opt-owned HTTP client, in its own module outside the core layer, and never through `typed_call`. Its endpoint is still chosen by the adapter's role-to-tier table (role `visual_analyst`, local tier), and each call writes the existing audit line.

A failure of a configured analyst is evidence, not a halt. After its own bounded retries, an unreachable or malformed analyst leaves the affected outputs unscored with missing evidence naming the cause; the run fails with `evaluator_failed` only when nothing was scored.

A missing analyst endpoint, or an unset key, degrades evaluation instead of refusing it (lead, 2026-12-16). The run still renders, decodes and measures; nothing is judged, the aggregates are absent rather than zero, the run is complete, and the manifest records why. `clo optimize` keeps its chain-start refusals, so unjudged evaluation serves standalone runs only.

## Rationale

- The analyst's call would otherwise be rebuilt at the port, and the SDK loop offers no replacement primitive for adapter-internal calls.
- The analyst is a stage of the plugin evaluator, not a role: it has no abandon reason, and halting the chain because one image could not be judged discards renders and metrics that are still valid evidence.
- An invented placeholder score would read as a measurement. Absent aggregates are honest, and optimus already treats them as no improvement.

## Consequences

- The ADR-0012 row for an unavailable vision endpoint is superseded: the call site retries, then records `analyst_unavailable` on the group's outputs. A schema burnout records `analyst_malformed`. Neither halts.
- The analyst client is synchronous and owns no event loop, so ADR-0015's note that the analyst rides the facade thread no longer applies.
- Schema retry and transient classification for the analyst are comfy-opt's code, not optimus's. The proposer critic and the output transform still use `typed_call` until they are built on the SDK loop.
- `docs/model.md` owns the retry, audit, degradation and evidence rules; `docs/agent-design.md` owns the prompt and response schema.
