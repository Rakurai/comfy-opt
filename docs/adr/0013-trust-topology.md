# Trust is structural content-flow discipline, not endpoint capability

Some content flowing through a comfy-opt chain is confidential — proprietary prompts, private model paths, unreleased product names, PII embedded in goal descriptions. The user wants two things at once: a **frontier** planner and proposer (the only roles that need frontier-tier reasoning, and the ones most likely to run on a hosted API), and a guarantee that confidential content never reaches those hosted roles or the durable git history.

The naive resolution — propagate a `trusted` boolean through the chain, declare `accepts_trusted` per endpoint, and run a pre-call wire check that halts on mismatch — was **rejected**. Optimus has no carrier for such a flag (`IterationContext`, `RunnerOutput`, `EvaluationResult` carry no trust bit; `RoleRunner.run_role` receives no trust argument) and no halt class a bespoke trust exception could cleanly use. More importantly, the machinery is unnecessary: trust is decidable **structurally** and **by role identity**, with no runtime flag at all.

*Historical scope.* The guarantee below describes an intended boundary. A free-text scrubber leaked a value in a scripted trial and filesystem access reached the ignored sidecar. The existing implementation cannot safely release confidential inputs to hosted roles.

*Delivery status.* Delivered: handles, the sidecar and goal partition, assembler substitution, endpoint selection by role identity, and an audit line holding role, endpoint, tier and outcome. Pending design: the Output transform, the generated `trusted-content` skill, the audit fields for scrubbing and retries, and the partition hash. The scripts named `runner.py` below are the adapter's runner module (ADR-0017).

## The mechanism: handles + sidecar

Confidential **values** are extracted to a sidecar — `goal.trusted.yaml` — that is `.gitignore`d by default and never enters chain history. The decomposed workflow and the non-trusted goal carry only **references** to those values. The frontier roles see references; they never hold the content, so there is nothing for them to leak. This is a structural property ("the content was never in their context"), not an output-checking contract.

Three carriers:

- **Trusted variables.** A surface yaml or prompt string contains `{{hero_product}}`; the value `"the XYZ-3000 prototype"` lives only in `goal.trusted.yaml` under `trusted_variables`. The proposer edits surrounding language, moves or drops the reference — composition is normal authoring — and the **Assembler** (`runner.py`) substitutes `{{name}}` → value at submission, inside the trusted boundary, after surface merge and before the workflow reaches ComfyUI.
- **Goal partition.** A Pydantic split between `Goal` (non-trusted: `task_type`, axis names + weights + labels, structural pinned inputs) and `TrustedGoal` (trusted-only: `prompt`, `negative_prompt`, per-axis descriptions, element-list descriptions, `style_targets`, `notes`). The trusted boundary loads both; only the non-trusted half reaches frontier roles. The planner reasons over `axis "brand_alignment" (weight 0.4)` without ever seeing what brand_alignment *means*.
- **Trusted pinned-input values.** A pin flagged `trusted: true` in `goal.yaml` routes its value to the sidecar's `pinned_input_values["<node>.<input>"]`; the hosted goal carries the structural reference only.

## The endpoint-tier split

Trust maps to model tier, and tier maps to endpoint **statically by role identity**:

- **Frontier tier** (hosted, confidential-content-forbidden): planner, proposer — the only roles needing frontier reasoning, the only ones that may call a hosted API, and therefore the only ones that must never see trusted content.
- **Local tier** (trusted-content-safe): success evaluator, failure evaluator, VisualAnalyst, proposer critic — locally hosted, safe to feed resolved trusted values.

comfy-opt's **RoleRunner** (returned from `adapter.role_runner(role)`) selects each framework role's deployment by identity; optimus's `DefaultRoleRunner` uses a single deployment for all roles, so the per-role selection is comfy-opt's. Adapter-internal `typed_call` sites (analyst, critic) pick their own endpoint directly. This per-role endpoint selection is the **only** surviving piece of the original endpoint topology — the trust *flag*, `accepts_trusted` declarations, bundle inheritance, the wire check, and the trust-halt are all gone. Configuration lives in `platform_config.role_endpoints`.

## Three touchpoints — no enforcement layer on planner or proposer

1. **Goal-schema partition.** `Goal` / `TrustedGoal`; only the non-trusted half is passed to frontier roles.
2. **Assembler substitution.** `runner.py` substitutes `{{name}}` → trusted value at submission, locally, inside the trusted boundary — the one point literal trusted content enters the flow toward ComfyUI.
3. **Output-transform awareness.** The evaluators (local tier) legitimately read resolved trusted values to judge against them, so their prose may echo trusted content. The **Output transform** (ADR-0007) redacts that echo before evaluator output crosses to the frontier roles or the durable commit. It learns what to redact from an **injected skill** generated from the sidecar at chain start (`comfy_opt/skills/system/trusted-content.md`), mounted on the transform and on every local-tier consumer.

We do not police the planner or proposer. They never had the content. Composition around a referenced field is normal authoring, not a violation.

## The scrubber's existence is derived, not configured

The Output transform is **not** a user-authored mandate with an `enabled` flag. Its prompt composes through the same layered `skills.yaml` machinery as the other prompt-bearing entries, while its activation and redaction data derive from `goal.trusted.yaml`: chain start generates the trusted `name: value` redaction pairs (always, when present) plus optional free-prose chunks the user may add to the sidecar (e.g. `scrub_mandate`) as the `trusted-content` composition input. Sidecar present with trusted content → the skill mounts and the scrubber runs (even with no extra prose). Sidecar absent, or trusted fields empty/commented → the transform is identity and scrubbing is skipped. The sidecar is the single trust input; there is no separate mandate file. The model is configurable; the system-default transform contract is fixed infrastructure.

## Trust is orthogonal to tunability

A trusted value does **not** freeze the field that references it. A tunable surface field `text: "A photo of {{hero_product}} on a beach"` stays fully editable — the proposer rewrites "on a beach", relocates or drops the `{{hero_product}}` handle — because the field holds only a reference, not the value. Trust hides *values*, not *fields*; it is not a freeze source. (A trusted *pinned* value is frozen, but because it is pinned.)

## Why this lives in comfy-opt, not optimus

The optimus framework provides primitives, not policy (their ADR-0011). Trust enforcement is policy: which content is confidential, how it is partitioned, the sidecar format, the injected-skill generation, the endpoint-tier assignment. The framework provides the seams — `role_runner(role)` for per-role endpoint selection, `post_process` for the output boundary, `context_provider` for what reaches frontier-role prompts — and stays out of the way.

## Consequences

- **A scrubber failure Halts the chain** (ADR-0007). The transform is not a Role and cannot abandon; a scrubber that can't produce valid output over retries raises `TransientCallError` rather than emit unscrubbed content. A safety failure halts — it does not silently degrade to a leak.
- **The RoleRunner's trust responsibility shrinks to endpoint selection + audit.** No wire check. It selects the deployment by role tier and emits the **Trust audit log** record (role, endpoint, `endpoint_tier`, whether the output was scrubbed) confirming frontier roles only ran on the frontier tier and evaluator outflow was scrubbed.
- **The sidecar never enters chain history.** `.gitignore`d by default; the user may `chmod 600` it, vault it, or commit it to a separate trusted-only repo. If absent, the system runs in "no confidential content" mode and descriptions live inline in `goal.yaml`.
- **Scaffolded `output/` is `.gitignore`d too.** The trust audit log, per-role debug captures (`role_calls/`), and raw media under `output/` hold resolved trusted content; the `comfy-opt import` scaffolder gitignores `output/` alongside the sidecar so that content never lands in durable git history. Optimus builds the commit envelope from the post-`post_process` agent output, not from any file under `output/`.
- **No trust-violation halt class is needed in optimus.** The property is guaranteed by construction (frontier roles never receive trusted content), so there is no runtime mismatch to detect.
