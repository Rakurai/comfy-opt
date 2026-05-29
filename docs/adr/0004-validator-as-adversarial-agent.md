# Validator is an adversarial agent, not a mechanical-only checker

Optimus's existing `patch_validator` skill (yaml/json parse + file-path surface compliance) is wrapped by a new workflow executor: an **adversarial LLM agent** that hunts for rule violations the mechanical layer cannot see — touching frozen keys inside a permitted surface file, broken connections, illegal parameter values for a given node type, structural-mutation policy breaches.

Two-layer design: mechanical pre-check first (cheap, deterministic, must pass), then adversarial agent. Adversary returns objections with severities; only `high` blocks. Mechanical-fail and adversarial-`high`-block share a single retry cap against the proposer (optimus's `policy.stop_conditions.validator_retry_cap`). On burnout the iteration becomes `Abandoned("validator-burnout")` with a marker commit (`CLO-Outcome: abandoned`).

The validator's job is **legality, not strategy**. "Does this patch follow the rules?" — not "does this patch further our intent?" Strategic critique is the next iteration's planner / agent-evaluator's job.

For comfy-opt specifically, "rules" means: no frozen-key writes (per the **Tunable / Frozen** precedence chain), no edits to structural connections in surface yamls, no parameter values out-of-range for the target node type per the live ComfyUI node catalog, no structural mutations (MVP scope: surface-only). The adversary's prompt addendum lists these rules; the context provider injects the current frozen-key set and the relevant node-catalog excerpts.

comfy-opt sources its rules from `policy.platform_policy.tuning` and `goal.yaml` pinned inputs — **not** from optimus's `Manifest.contracts`. The optimus revision flagged that `Manifest.contracts` may not carry enough detail to drive `high`-severity decisions for the *generic* adversarial validator (an open question on their side); comfy-opt sidesteps that question by carrying its own rule sources.

## Why

- File-path surface compliance approves any change to a surface yaml file but cannot enforce per-key freezes. A purely mechanical extension to handle yaml keys would replicate parts of the goal/policy schema in the validator and drift.
- An LLM agent naturally absorbs new constraint types (frozen keys, node-type parameter ranges, structural-mutation policy) as prompt additions rather than schema edits.
- Keeping mechanical pre-check is non-negotiable: cheap deterministic failures (yaml-doesn't-parse, wrote-outside-surface) should never wait on an LLM.

## Considered alternatives

- **Pure mechanical validator extended to know yaml-key paths.** Rejected: requires teaching optimus's validator about platform-specific schema (frozen keys, node-type parameter ranges), which violates the platform-agnostic boundary.
- **Adapter provides a full agent factory `create_validator()`.** Rejected: inconsistent with the prompt-fragment pattern used for the other roles (ADR-0002).

## Consequences

- The PlatformAdapter contributes a validator prompt addendum + context provider. comfy-opt's addendum injects the frozen-keys list, structural-mutation policy, and surface-yaml schema rules.
- Validator burnout is an **abandoned iteration** with reason `"validator-burnout"` — a marker commit is written (`CLO-Outcome: abandoned`), `max_iterations` is not consumed, `max_abandoned_iterations` bounds the count.
