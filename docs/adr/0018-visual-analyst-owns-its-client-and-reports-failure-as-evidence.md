# The visual analyst owns its model client and reports failure as evidence

**Configuration update.** The SDK integration supersedes the endpoint setting below. Use `platform_config.analyst` and the [current declaration rules](../operator-proof.md). The decision to give the analyst its own client still applies. Optimus requires a usable primary metric to record a measurement. A missing assessment can therefore halt optimization even when standalone evaluation retains its image.

## Context

Earlier decisions placed the visual analyst's model call on optimus's `typed_call` primitive and treated an unavailable vision endpoint as a transient failure that halts the chain. Optimus's SDK-native loop retires `typed_call`, the role runner and the per-call `Endpoint` value, so a call built on them would be rebuilt when comfy-opt ports to that loop. The evaluator-pipeline feature also had to decide what a standalone `clo evaluate` does when no analyst endpoint is configured: the proven baseline evaluates a workflow with no `role_endpoints` at all. Optimus accepts an evaluation result without its primary metric but never counts it as improved.

## Decision

The visual analyst calls an OpenAI-compatible chat endpoint through a comfy-opt-owned HTTP client, in its own module outside the core layer, and never through `typed_call`. Its endpoint is `platform_config.role_endpoints.local`.

A failure of a configured analyst is evidence, not a halt. After its own bounded retries, an unreachable or malformed analyst leaves the affected outputs unscored with missing evidence naming the cause; the run fails with `evaluator_failed` only when nothing was scored.

A missing analyst endpoint, or an unset key, degrades evaluation instead of refusing it (lead, 2026-12-16). The run still renders, decodes and measures; nothing is judged, the aggregates are absent rather than zero, the run is complete, and the manifest records why.

## Rationale

- The analyst's call would otherwise be rebuilt at the port, and the SDK loop offers no replacement primitive for adapter-internal calls.
- The analyst is a stage of the plugin evaluator, not a role: it has no abandon reason, and halting the chain because one image could not be judged discards renders and metrics that are still valid evidence.
- An invented placeholder score would read as a measurement. Absent aggregates are honest, and optimus already treats them as no improvement.

## Consequences

- A transient or malformed analyst answer records `analyst_unavailable` or `analyst_malformed` on the group's outputs. Neither halts.
- The analyst client is synchronous and owns no event loop (ADR-0015).
- Schema retry and transient classification for the analyst are comfy-opt's code, not optimus's.
- `docs/model.md` owns the retry, degradation and evidence rules.
