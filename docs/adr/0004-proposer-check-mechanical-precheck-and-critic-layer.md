# Proposer check has a mechanical Proposer precheck + advisory Proposer critic layer

*Delivery status.* The decision stands as design. Neither layer is delivered by the published software, and the proposer check is pending redesign against optimus's SDK-native loop.

The patch proposer is gated by a **Proposer check** (per CONTEXT.md and ADR-0011) — not a peer role, but the proposer's check stage. Two layers:

1. **Proposer precheck** (`adapter.proposer_precheck`) — deterministic; builds internal `ComfyObjection`s for the categorical rules (`frozen_key_touched`, `freeze_list_drift`, `node_id_renumbered`, `surface_template_inconsistency`) and down-projects them to optimus's wire `ProposerCheckObjection = {severity, message}` (ADR-0016). Floor: **any** non-empty objection re-feeds the proposer — the gate is binary, severity does not tier (optimus has no severity-based routing).
2. **Proposer critic** — one advisory LLM call made via `typed_call`. Reads diff + the precheck's objections + freeze list + commit message + the comfy-opt-native workflow inspection (`comfy_workflow_inspector`, which maps template nodes to surface files) + the **ComfyUI graph-shape check** output. The graph-shape check parses an *assembled* workflow (surfaces merged over template, `{{name}}` handles substituted to their trusted values); a handle-laden template is not parseable and ComfyUI would mis-reject it. The critic runs on the local/trusted tier (ADR-0013), so it receives the assembled, substituted workflow directly — no dummy substitution and no second scrubber on the validation result. Emits **free prose** appended to the mechanical findings.

The combined output is a single **Feedback** block re-fed to the proposer. The critic has **no structured-output schema, no own retry, no own burnout reason** — its output shape isn't load-bearing because the proposer reads it as prose, and its retry budget is the patch_proposer Role's loop budget per ADR-0011. A transient LLM call failure on the critic surfaces to the proposer as prose feedback ("the check could not be completed due to <error>") rather than halting the chain; the iteration proceeds with mechanical-only feedback.

On any non-empty mechanical objection (or critic prose feedback) the proposer retries; the cap (`policy.stop_conditions.proposer_check_retry_cap`) on burnout produces an abandoned iteration with reason `proposer_check_burnout`.

The check's remit is **legality, not strategy**. "Does this patch follow the rules?" — not "does this patch further our intent?" Strategic critique is the next iteration's planner / agent-evaluator's job.

For comfy-opt specifically, "rules" means: no frozen-key writes (per the **Tunable / Frozen** precedence chain), no edits to structural connections in surface yamls, no parameter values out-of-range for the target node type per the live ComfyUI node catalog, node-IDs preserved across structural mutations (ADR-0009). The critic's prompt addendum lists these rules; the context provider injects the current frozen-key set and the relevant node-catalog excerpts.

comfy-opt sources its rules from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs. `BasePlatformAdapter` defaults `proposer_precheck` to `[]` and `proposer_check` to `None`, which is the right behavior for adapters without these rules — no-op until extended.

## Why

- File-path surface compliance approves any change to a surface yaml file but cannot enforce per-key freezes. A purely mechanical extension to handle yaml keys would replicate parts of the goal/policy schema in the check and drift.
- A critic layer naturally absorbs new constraint types (frozen keys, node-type parameter ranges, structural-mutation policy) as prompt additions rather than schema edits.
- Keeping a deterministic precheck is non-negotiable: cheap mechanical failures (yaml-doesn't-parse, wrote-outside-surface) should never wait on an LLM.
- Treating the critic's contribution as **prose feedback** (not a structured peer role) avoids spending design effort on its output schema, retry policy, and burnout reasons. The proposer reads prose well enough; mechanism cost was paying for nothing.

## Considered alternatives

- **Pure mechanical check extended to know yaml-key paths.** Rejected: requires teaching optimus about platform-specific schema (frozen keys, node-type parameter ranges), which violates the platform-agnostic boundary.
- **A full LLM peer role with structured objection output, schema-retry, and its own burnout reason.** Rejected: the peer-role framing implied an output contract the critic doesn't actually need — the proposer reads prose. Treating the critic as advisory removes the ceremony for no loss; the call lives inside the proposer's retry loop on the framework side.
- **Adapter provides a full agent factory `create_validator()`.** Rejected: inconsistent with the prompt-fragment pattern used for the other roles (ADR-0002).

## Consequences

- The PlatformAdapter contributes a proposer-critic prompt addendum + context provider (used during the critic call). comfy-opt's addendum injects the frozen-keys list, structural-mutation policy, and surface-yaml schema rules.
- Proposer-check burnout is an **abandoned iteration** with reason `"proposer_check_burnout"` — a marker commit is written (`CLO-Outcome: abandoned`), `max_iterations` is not consumed, `max_abandoned_iterations` bounds the count.
- comfy-opt plugs into the proposer check via `adapter.proposer_check(diff, ctx, plan, prior)`, which the framework calls inside the proposer's retry loop. The prompt addendum + context provider (proposer-side) inject the freeze list, structural-mutation policy, and surface-yaml schema rules.
