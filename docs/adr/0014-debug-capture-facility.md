# Debug capture: per-role opt-in capture of LLM call inputs and raw outputs

The trust audit log (ADR-0013) records *that* an LLM call happened, on *which endpoint tier*, and *whether its output was scrubbed*. It does not record *what* was sent or *what came back*. For investigating model fit — "the success_evaluator is failing schema 30% of the time, why?" — we need the prompt and the raw output, not just retry counts.

*Delivery status.* Accepted design, not delivered: the published software has no capture code and no `debug` policy key. ADR-0018 removes the VisualAnalyst from the `typed_call` sites below; capture for the analyst, which has its own client, is pending design.

This ADR specifies the debug-capture facility: per-role opt-in capture of full prompt + raw pre-`post_process` model output, written to disk for offline inspection.

## The mechanism

**Per-role opt-in via policy.** `policy.platform_policy.debug.capture_role_calls: list[str]` enables capture per role. Empty list (the default) is no capture; `["*"]` enables capture for every role; named roles (`["success_evaluator", "patch_proposer"]`) enable capture for those only. Cost at the call site is one if-statement; benefit is investigating one role at a time without drowning in volume from the others.

**Applies to every LLM call site comfy-opt owns.** The four primary Roles are wrapped by comfy-opt's **RoleRunner** (ADR-0013); capture lives there. Adapter-internal `typed_call` sites (the **VisualAnalyst** VLM call, the **Proposer critic**) are wrapped by the same helper that handles trust check and audit logging; capture lives there too. The role-name strings used in `capture_role_calls` cover both surfaces (e.g. `"success_evaluator"`, `"visual_analyst"`, `"proposer_critic"`).

**What's captured.**
- Full prompt: system prompt + composed skill content + user message + injected context.
- Raw model output, **pre-schema-validation** and **pre-`post_process`**. The point is to see what the model actually said before any downstream processing.
- Schema-retry feedback messages and their bad outputs (each retry attempt is its own captured record).
- Final accepted output (or burnout marker when the role abandoned).

**Storage.** `output_dir/<run-id>/<iter-id>/role_calls/<role>-<call-n>.json`, one file per LLM call (including each retry attempt). JSON for easy inspection.

**Trust posture.** Capture content is always trusted. Files written by the debug-capture facility are sinks — never re-read by any role's context provider, never quoted into commit envelopes, never sent to any endpoint. The facility is a one-way write to local disk. There is no runtime trust decision about whether to enable capture; the user opts in via policy, and the trust posture is fixed: anything captured stays trusted.

## Why per-role

A `debug_capture: bool` flag would either drown the user in capture from every role on every iteration, or be too coarse to investigate the one role that's actually misbehaving. Per-role enabling keeps the surface honest: the user names the roles they care about, and capture happens only there. The cost of supporting per-role from day one is one list lookup per call site — negligible.

## Why pre-`post_process`

The Output transform may rewrite prose fields per the user's mandate. For model-fit investigation, the user needs to see what the model said *before* the transform interpreted it. Capturing post-transform output would make it impossible to distinguish "the success_evaluator hallucinated an axis" from "the transform rewrote a real axis into something nonsensical."

## Consequences

- **The capture facility is the model-fit investigation surface.** There is no separate tuning telemetry. Token counts, latency, and cost are not captured (cost is not tracked at all per the comfy-opt scope; latency and token counts are observable from the captured files if needed but are not the primary signal).
- **Capture volume is bounded by per-role enabling.** A run with no roles enabled (the default) writes nothing. A run with `["success_evaluator"]` writes one file per success-evaluator call (typically 1–3 per iteration, more if schema-retrying). A run with `["*"]` produces order-of-magnitude more output.
- **The audit log (ADR-0013) and debug capture are complementary.** Audit log: always-on, structured metadata, no content. Debug capture: opt-in, full content, per-role. The two together cover both "did trust enforcement work?" and "is this model fit for purpose?"
- **No runtime decision logic about capture.** The comfy-opt-side wrapper checks `policy.platform_policy.debug.capture_role_calls` once at chain start and computes a per-role boolean; per-call dispatch is a single dict lookup. No mid-chain reconfiguration.
- **Captures are local-only.** They are not shipped anywhere by default. If a user wants to share a capture with someone (a model vendor's debugging team, for example), they do so explicitly by copying the file. The facility itself does not exfiltrate.
