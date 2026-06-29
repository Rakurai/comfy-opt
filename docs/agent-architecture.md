# Agent architecture (companion to PRD.md and agent-design.md)

System architecture for comfy-opt's agent layer: trust topology, trusted-content references, role execution modes, initial model tier assignment, escalation triggers. Concerns the cross-role infrastructure that the per-role content in [`agent-design.md`](agent-design.md) hangs off, and that the protocol contracts in [`PRD.md`](PRD.md) reference.

## Status

Living. Sections that touch typed schemas are ADR-bound; trust topology in particular is owned by [ADR-0013](adr/0013-trust-topology.md).

## Scope split

- **This doc** — how the agent layer is *run*: which model class fills which **Role**, what trust posture each role's input carries, how a role's internal execution is shaped (one call, tool-using call, multi-stage pipeline, sub-graph), when a role escalates from a simpler to a more elaborate execution mode.
- **[`agent-design.md`](agent-design.md)** — per-role *content*: what each role reads in detail, the prose-level rules each role's prompt encodes, the skill-composition mechanism that assembles those prompts, the per-role taxonomies (planner strategy, mutation ladder, success classification, failure responsibility) that ride on each role's typed output.
- **[`PRD.md`](PRD.md)** — protocol/contract with optimus: schemas, the result router, file layout, MCP wiring, retry/burnout classification.

## Framing lens

We're optimizing for runtime structure that does work the *system* needs, not work that compensates for *model* limits. A structure can serve two purposes:

1. **Scaffolding the agent's reasoning inside one call** — taxonomies preventing mushy plans, anchors preventing miscalibrated scores, ladders preventing over-mutation. These compensate for cognitive limits inside one call.
2. **Cross-role / cross-iteration contract** — typed fields the next planner reads, classifications the next iteration's planner reads via chain history, anchors making scores comparable across calls.

A frontier reasoning model erodes the value of (1) but not (2). When evaluating any proposed structure, ask: which is it? Drop the (1) layer that depends on the model being weak. Keep the (2) layer that the system needs to learn across iterations.

The rule:

> Build structure where the task needs durable state, typed artifacts, auditability, reproducibility, or independent judgment.
> Do not build structure to compensate for model dumbness.
> *But* — where a role is trust-constrained to a non-frontier model (see § Trust topology), scaffolding that would otherwise be redundant becomes load-bearing. Tune scaffolding density per role to the model tier the role can actually reach.

## Trust topology

Per [ADR-0013](adr/0013-trust-topology.md), trust is **structural content-flow discipline**, not a propagated flag or an endpoint wire check. Confidential *values* are extracted to a `goal.trusted.yaml` sidecar (`.gitignore`d, never in chain history); the decomposed workflow and the non-trusted goal carry only **references** (`{{name}}` handles, axis labels standing in for hidden descriptions). The two **frontier roles** — planner and proposer — see only references, never values, so there is nothing for them to leak. The **local-tier roles** (evaluators, VisualAnalyst, proposer critic) run on user-designated trusted-safe endpoints and may see resolved trusted values.

The rule: evaluator *inputs* (raw `RunnerOutput` / `EvaluationResult`, which may echo resolved trusted values) are read on the local tier; evaluator *outputs* cross to the planner, proposer, and durable commit envelope, which run on the frontier tier and live in chain history. The **Output transform** is the boundary-crossing seam — it redacts any trusted content the evaluators echoed before that output crosses. There is no `trusted` flag to clear and no wire check: the property is guaranteed by construction (frontier roles never receive trusted content) plus the scrub on evaluator output.

Mapping that rule onto every role gives this topology (trust posture = endpoint tier: **non-trusted = frontier**, **trusted = local**):

| Role | Reads | Trust posture |
|---|---|---|
| experiment_planner | post-transform commit envelopes, `prior_terminal`, **hosted partition** of goal (axis labels + structural fields, no descriptions) | non-trusted |
| patch_proposer | template/surfaces (with `{{trusted_variable}}` references whose values it never sees), post-transform planner context, MCP read tools | non-trusted |
| proposer_critic | diff, commit message, MCP inspector + graph-shape check on the **assembled workflow** (with `{{name}}` references substituted to trusted values) | **trusted** |
| visual_analyst | sampled frames + **trusted partition** of goal (full descriptions, element lists, resolved variable values) | **trusted** |
| success_evaluator | raw `EvaluationResult` (incl. analyst prose) + history + trusted goal partition | **trusted** |
| failure_evaluator | raw `RunnerOutput` (incl. stderr, partial artifacts) + diff | **trusted** |
| Output transform | the agent-evaluator output it's transforming | **trusted** (by definition — it *is* the boundary) |

The proposer critic is **local/trusted** because its ComfyUI graph-shape check must parse the *assembled* workflow — surfaces merged over template with `{{name}}` handles substituted to their trusted values. A handle-laden workflow is not parseable (ComfyUI mis-rejects a `{{hero_product}}` where an int or enum is expected), so the only meaningful graph-shape probe runs over substituted content. Putting the critic on the local tier lets it read that content directly, with no dummy-substitution path and no second scrubber on the validation result. Its adversarial value is preserved within the local tier through a distinct prompt persona (and a different local model family where the user has one).

The asymmetry between "user input" (template, surfaces, prompts the user typed) and "system observation" (frames the model generated, what the analyst saw, what stderr captured) is one load-bearing distinction. The other is that user-input *itself* may be sensitive (confidential prompts, unreleased product names, proprietary brand language); we resolve that with structural partition rather than by demoting the non-trusted roles to trusted-only — see § Trusted-content references.

Non-trusted roles handle structural skeleton + sanitized history; trusted roles handle observation space + the trusted partition of user input. The Output transform bridges trusted observations into non-trusted durable history.

### Tier is user-designated, not strictly local-vs-hosted

The "trusted-safe" (local) tier need not be on-machine — it is whatever endpoint the user designates as safe for confidential content. A user with a private Anthropic deployment, a company-internal LLM gateway, or a self-hosted Llama routes the local-tier roles there; a user without such infrastructure routes them to an on-machine VLM. The frontier tier is wherever the user runs the planner/proposer (typically a hosted API). The assignment is per-role and static.

### Endpoint configuration

```yaml
# manifest.platform_config
endpoints:
  - name: hosted_openai
    url: https://api.openai.com/v1
  - name: local_ollama
    url: http://localhost:11434/v1
  - name: company_gateway
    url: https://gateway.internal/v1

role_endpoints:        # frontier tier
  experiment_planner:    hosted_openai
  patch_proposer:        hosted_openai
                       # local tier
  proposer_critic:       local_ollama
  visual_analyst:        local_ollama
  success_evaluator:     local_ollama
  failure_evaluator:     local_ollama
  output_transform:      local_ollama
```

There is no `accepts_trusted` flag on endpoints. Tier is implied by which role an endpoint is assigned to: the planner/proposer endpoints are frontier (they only ever receive references + structural content), the rest — including the proposer critic — are local (trusted-safe). comfy-opt's **RoleRunner** reads `role_endpoints` and selects the deployment per role; optimus's `DefaultRoleRunner` uses one deployment for all, so this selection is comfy-opt's. The exact YAML shape lands when the manifest schema is drafted in PRD; the structural-trust principle is locked in ADR-0013.

### There is no trust-violation halt

The earlier design halted the chain when a "trusted bundle" was about to reach a "non-accepting endpoint." That wire check is gone: frontier roles receive only references by construction, so there is no runtime mismatch to detect. The structural mechanism (handles + sidecar + scrubber, § Trusted-content references) does the work without an enforcement layer on the planner or proposer. The one trust-adjacent halt that remains is an **Output transform** failure (ADR-0007): if the scrubber cannot produce valid output over retries it raises `TransientCallError` and halts rather than emit unscrubbed evaluator prose — a safety failure halts, it does not degrade to a leak.

## Trusted-content references

The naive trust topology forces a choice: either the user's goal and prompt content are non-trusted (and confidential prompts leak to hosted endpoints), or the planner is forced onto trusted-only models (and we lose frontier-tier strategic reasoning). Neither is acceptable when the user has confidential content *and* wants frontier planning.

The resolution: parts of the decomposed workflow that the user marks sensitive live in a sidecar trusted-only file. The planner and proposer see only the **field names** that reference those values — never the values themselves. At submission time, the assembler substitutes the values into the workflow inside the trusted boundary. The Output transform knows about the content (delivered as an injected skill — see below) and removes any leakage from evaluator output before it crosses to non-trusted durable history.

We do not police the planner or proposer. They never had the content; there's nothing to leak. Composition around a referenced field is normal authoring, not a violation. The trust property is a structural consequence of "the content was never in their context," not an output-checking contract.

This ships day one as the mechanism that makes "frontier planner + confidential goal" coexist.

### What gets referenced

Any field whose *value* is sensitive but whose *name and role in the workflow* are not. Two common shapes:

- **Goal axis content.** Axis name, weight, and score are non-trusted; axis description and the element lists driving the analyst's scoring are trusted-only. The planner reasons over `axis "brand_alignment" (weight 0.4): 0.42, +0.05` without seeing what brand_alignment *means*. The analyst, inside the trusted boundary, sees the full description and scores against it.
- **Workflow variable content.** A surface yaml string contains `{{hero_product}}`; the value `"the XYZ-3000 prototype"` lives only in the trusted sidecar. The proposer can edit surrounding language, add or drop the reference, restructure the prompt — composition is normal — and ComfyUI never sees `{{...}}` because the assembler substitutes at submission.
- **Sensitive pinned-input values.** A pin is `(node_id, input_name) → value`. Most pins are structural (`cfg: 7.5`); a pin like `node_6.text: "the XYZ-3000 prototype"` is sensitive. Per-pin `trusted: true` flag in `goal.yaml` routes the value to `goal.trusted.yaml` under `pinned_input_values["<node>.<input>"]`; the hosted goal carries the structural reference only.

The user decides the granularity. A user with no confidentiality posture writes a single non-trusted goal file with descriptions inline and no variable references — the mechanism is invisible. A user with strict posture labels axes opaquely (`axis_a`, `aesthetic_b`) and routes all sensitive prompt content through variables. The axis label *itself* is a confidentiality decision; the system doesn't constrain the choice but the Setup brief's checklist names it as a thing to think about.

### File layout

Sidecar:

```
goal.yaml             # non-trusted: task_type, axes (name + weight + label),
                      # structural pinned inputs (with trusted flags marking
                      # which values live in the sidecar)
goal.trusted.yaml     # trusted-only: per-axis description + element lists,
                      # trusted-variable values, pinned_input_values for trusted pins
```

The sidecar is `.gitignore`d by default in the scaffolded `clo/` setup; users may `chmod 600` it, vault it, or commit it to a separate trusted-only repo. The non-trusted file commits to chain history normally; the trusted file never enters chain history. If `goal.trusted.yaml` is absent, the system runs in "no confidential content" mode and descriptions live in `goal.yaml`.

### Goal partition, field by field

| Field | Hosted (`Goal`) | Trusted (`TrustedGoal`) |
|---|---|---|
| `task_type` | ✓ | |
| `prompt` | | ✓ |
| `negative_prompt` | | ✓ |
| `required_elements` | name list | description per element |
| `optional_elements` | name list | description per element |
| `forbidden_elements` | name list | description per element |
| `style_targets` | | ✓ |
| `video_targets` | structural fields (segment count, duration) | descriptive prose |
| `axes` | name + weight + label | description + element refs |
| `pinned_inputs` | node refs + input names + structural values | values for pins flagged `trusted: true` |
| `notes` | | ✓ |
| `trusted_variables` | declared names | name → value map |

Element names and axis labels are user-chosen identifiers and rarely sensitive in practice; the partition treats them non-trusted by default, with opaque naming as the escape hatch if a user ever needs name privacy. Field content is what the trusted partition exists to protect.

Per-pin trust flag for sensitive pinned-input values:

```yaml
# goal.yaml
pinned_inputs:
  - node: "3"
    input: cfg
    value: 7.5             # non-trusted; literal value
  - node: "6"
    input: text
    trusted: true          # value lives in goal.trusted.yaml under pinned_input_values["6.text"]

# goal.trusted.yaml
pinned_input_values:
  "6.text": "the XYZ-3000 prototype"
```

### Three touchpoints

The mechanism lives at three boundaries — no enforcement layer on the planner or proposer:

1. **`goal_schema` partition.** Pydantic split between `Goal` (non-trusted) and `TrustedGoal` (trusted-only). The trusted boundary loads both; only the non-trusted half is passed to non-trusted roles. Hosted goal carries axis labels and references to trusted-variable names; trusted goal carries the values.
2. **Assembler substitution.** Inside `runner.py`, after surface merge and before submission to ComfyUI, the assembler substitutes `{{name}}` → trusted value from the sidecar. This is the only point literal trusted content enters the data flow toward ComfyUI; it happens locally inside the trusted boundary by definition.
3. **Output-transform awareness via injected skill.** The Output transform — the trusted → non-trusted boundary — knows about trusted content via an *injected skill* generated from the sidecar at chain-start. `comfy-opt import` (or chain-start) reads `goal.trusted.yaml` and writes a markdown skill (e.g. `comfy_opt/skills/system/trusted-content.md`) which the system-defaults `include` list mounts on the Output transform and on every other trusted-only consumer (visual_analyst, success_evaluator, failure_evaluator). The transform reads the values from its system addendum, not from the sidecar at run time. The skill is regenerated whenever the sidecar changes (between chains, not within a chain — see § Lifecycle).

### Lifecycle

The trusted partition is read once at chain-start. The trusted-content skill is generated once at chain-start. Mid-chain edits to `goal.trusted.yaml` do nothing until the chain restarts — the same no-hot-reload rule that governs `skills.yaml`.

The chain-start log records the SHA of the loaded trusted partition (not its contents) so a future reader can verify whether two runs used the same trusted state without exposing values.

### Trust enforcement on prompt content

The auto-generated trusted-content skill (which embeds sidecar values so the scrubber and local-tier consumers know what to redact / what a reference resolves to) is mounted **only on local-tier roles** — VisualAnalyst, success/failure evaluators, Output transform. The composition engine never includes it in a frontier role's (planner / proposer) prompt; that exclusion is by role identity, decided at chain-start, not by a runtime endpoint check. A frontier role's prompt is structurally incapable of carrying trusted content because the composer never puts it there.

### What the planner / proposer give up

Honest accounting:

- **Strategic blindness over trusted axes.** The planner can write "axis_a improved 0.05 when sampler.cfg rose; trade-off: axis_b dropped." It can't write "the brand-alignment axis improved because the prompt emphasized teal." Cross-iteration lessons stay structurally readable but lose semantic grounding on trusted axes. A user-side projection tool (re-injecting descriptions when reading their own chain history) is open — see § Open questions.
- **Composition around opaque tokens.** Editing prompt text when part of it is a `{{...}}` reference is mildly harder than editing a fully visible prompt. Frontier models handle this fine in practice. The proposer is not constrained — it can drop a reference, add one, restructure freely; what it cannot do is invent the value (it doesn't know the value).
- **Axis-label choice is a confidentiality decision.** Labeling an axis `product_alignment` reveals something even with the description trusted. Users with strict posture label opaquely. The Setup brief's checklist names this.

Opt-in by sidecar existence; granular by user choice in axis labels and which surface fields use variables.

### The architectural consequence

Trusted-only endpoints, in a typical deployment, are weaker than hosted-frontier — a user running Ollama on consumer hardware has access to mid-tier models, not frontier ones. This inverts the framing-lens calculus *for those specific roles*: when a role can't reach a frontier model, structure that would otherwise be (1) scaffolding becomes (2) load-bearing. Score anchors, classification enums, and explicit decision taxonomies are *more* important on the success_evaluator and VisualAnalyst than on the planner, exactly because the planner can run a frontier model and the evaluator may not.

So the framing lens needs a third clause:

> Where a role is constrained by trust to a non-frontier model, scaffolding that would otherwise be redundant becomes load-bearing for that role. Tune scaffolding density to the model tier the role can reach, not to the model tier the *system* defaults to.

Practical consequence: model-assignment tables list both a non-trusted default and a trusted fallback, and roles whose trusted fallback is a non-frontier tier carry heavier prompt scaffolding than their non-trusted sibling roles.

## Role execution modes

A role's `mode:` declares its execution shape. The role's external contract (input → typed output) is constant; the mode determines how that's filled.

| Mode | Shape | When |
|---|---|---|
| `single_call` | one model call → typed output (with schema retry) | the default for reasoning-only roles |
| `single_call_with_tools` | one model call with interleaved tool use → typed output | proposer; any role that needs MCP / file reads |
| `media_pipeline` | structured stage sequence (per-segment vision → cross-segment text synthesis → deterministic aggregation) | VisualAnalyst |
| `staged_graph` | role decomposes into sub-calls with intermediate typed artifacts | escalation only — see triggers below |
| `panel_review` | N independent calls + synthesis | escalation only — see panel_review caveat below |

**Panel review is expensive and produces consensus sludge unless the panelists have meaningfully different evidence or mandates.** Reserve only for: final candidate comparison (cross-chain selection, future), high-cost structural-mutation approval (level-7 custom-node creation), ambiguous evaluator disagreement that the success_evaluator alone can't resolve, safety/compliance-sensitive Output transform review. Not normal iterations. Currently no role uses this; we keep it in the enum so escalation has a name when it eventually fires.

## Initial model assignment

Proposed defaults. We name **tiers** rather than concrete models so the contract is stable across model releases; current candidates per tier are listed below. Roles split by **trust posture** (per § Trust topology) — trusted-only roles route to a user-designated endpoint that is typically weaker than hosted-frontier, so their tier defaults are different from their non-trusted siblings.

| Role | Trust | Default tier | Trusted-only fallback tier | Mode | Reasoning effort |
|---|---|---|---|---|---|
| experiment_planner | non-trusted | frontier_reasoner | (n/a — never trusted-only) | `single_call` | high |
| patch_proposer | non-trusted | frontier_reasoner | (n/a) | `single_call_with_tools` | high |
| proposer_critic | trusted | trusted_reasoner | trusted_reasoner | `single_call` | medium |
| visual_analyst | trusted | trusted_multimodal | trusted_multimodal | `media_pipeline` | medium |
| success_evaluator | trusted | trusted_reasoner | trusted_reasoner | `single_call` | medium |
| failure_evaluator | trusted | trusted_reasoner | trusted_reasoner | `single_call` | high |
| output_transform | trusted | trusted_reasoner | trusted_reasoner | `single_call` | low |

### Tier definitions

- **frontier_reasoner** — best-available reasoning + long-context model on any endpoint. Used where strategic synthesis, causal attribution, or honest-uncertainty judgment matters and the role's trust posture allows non-trusted endpoints. Current candidates: GPT-5.5, Claude Opus 4.8, Gemini 3.1 Pro (text mode).
- **frontier_multimodal** — best-available vision-capable model on any endpoint. Often a different family from `frontier_reasoner`. Current candidates: Gemini 3.1 Pro, Claude Opus 4.8 (multimodal), GPT-5.5 (vision mode). *Note: in practice the VisualAnalyst is trusted-only, so this tier is rarely used unless the user designates a hosted multimodal endpoint as accepting trusted content.*
- **trusted_reasoner** — best reasoner the user has designated as accepting trusted content. May be a frontier model (private gateway / company-internal deployment) or a self-hosted mid-tier model (Ollama, LM Studio). The system does not assume frontier capability here. Current candidate examples: Llama-3.x-instruct via Ollama, a private Claude/OpenAI gateway, qwen2.5-coder.
- **trusted_multimodal** — best vision model the user has designated as accepting trusted content. Almost always a self-hosted VLM at MVP. Current candidate examples: Qwen2-VL via Ollama, llava-1.6, Pixtral.
- **mid_reasoner** — capable but cheaper/faster, non-trusted. Tight prompt + good structured-output adherence. Current candidates: GPT-5.4-mini, Claude Sonnet 4.6, Claude Haiku 4.5, Gemini 3.1 Flash.

### Tier asymmetry has a downstream consequence

`trusted_reasoner` and `trusted_multimodal` may be substantially weaker than their hosted equivalents. Per the framing lens's third clause, this means scaffolding density rises on trusted-only roles: VisualAnalyst score anchors, success_evaluator classification enum, failure_evaluator responsibility enum, and the Output transform's schema-enforced merge are all carrying load that a planner-on-frontier-Opus could shrug off. We accept this asymmetry rather than weakening the trust boundary.

### Bundled vs. per-role models

Bundling is constrained by trust posture. The non-trusted roles (planner, proposer) can share one `frontier_reasoner`; the trusted roles (proposer_critic, success_evaluator, failure_evaluator, VisualAnalyst, Output transform) can share one `trusted_reasoner` and/or one `trusted_multimodal`. Bundling across the trust boundary is forbidden — that's what the trust boundary *is*.

```yaml
role_bundle:
  non_trusted:
    roles: [experiment_planner, patch_proposer]
    model_ref: default_frontier_reasoner   # may be cost-tuned per role within this bundle
  trusted:
    reasoner_roles: [proposer_critic, success_evaluator, failure_evaluator, output_transform]
    multimodal_roles: [visual_analyst]
    reasoner_ref: default_trusted_reasoner
    multimodal_ref: default_trusted_multimodal
```

**Benefits of bundling within a trust group:** consistent domain understanding, less prompt tuning, fewer cross-model disagreement modes.

**Risks within the non-trusted bundle:** correlated blind spots, self-confirming explanations across planner ↔ proposer. The counter-pressure is the **proposer critic**, which checks the proposer's diff — but the critic now lives in the *trusted* bundle (it needs the assembled workflow to run its graph-shape check, § Trust topology), so it is already a different model family from the proposer. Within the trusted bundle the critic should still run a *distinct prompt persona* to preserve adversarial value, and a different local model where the user has one.

**Risks within the trusted bundle:** the success_evaluator and failure_evaluator share the same trusted reasoner, which is fine — they handle different inputs and produce different outputs, no adversarial pressure needed between them. The Output transform sharing the trusted reasoner means a single trusted model both *generates* the evaluator's prose and *transforms* it; we accept this because the transform's load-bearing invariants (the adapter-owned prose-allowlist merge) don't depend on a separate model.

## Escalation triggers

A role starts at its default mode. It promotes to a more structured mode only on evidence:

### patch_proposer → `staged_graph`

Default `single_call_with_tools` is sufficient unless:
- the planner's `change_strategy` prose calls for a high-level structural mutation (the mutation ladder is shared prompt vocabulary, not a typed field — see [`agent-design.md`](agent-design.md) § Mutation ladder), **and**
- the workflow has many custom nodes / unusually complex template, **or**
- proposer-check rejected the prior attempt with structural objections, **or**
- previous iteration produced a `proposer_check_burnout` abandon

Sub-stages then look like: workflow inspector → patch planner → file editor → self-review.

### visual_analyst → `media_pipeline` with parallel segments

Default `media_pipeline` is already a pipeline. Promote to **per-segment-parallel** when:
- video duration > some threshold (~10s), **or**
- segment count > some threshold (~6), **or**
- VLM token cost per single call exceeds practical per-iteration budget

Sub-stages: parallel per-segment analysts → cross-segment consistency analyst → aggregator.

### planner → `staged_graph`

Default `single_call` is sufficient with current chain lengths and large context windows. Promote when:
- chain history exceeds practical single-call context, **or**
- planner repeatedly proposes stale / already-failed strategies (a real triggering event we'd see in debug captures, not a hypothetical)

Sub-stages would be: history retriever → strategy selector → hypothesis writer → risk assessor.

**Do not pre-build the staged_graph implementations.** Build them when the trigger fires. The contract (mode field on the role config) is what's needed up front; the implementation comes later.

### Evaluator calibration check

A poor VisualAnalyst can systematically poison the reward signal — no amount of planner sophistication recovers from a bad evaluator. With trusted-only VLMs that may be substantially weaker than frontier multimodal, this risk is real and asymmetric (the planner is on a frontier model; the evaluator may not be).

Setup-time calibration check, run by `comfy-opt import` (and re-runnable via `comfy-opt evaluator-check`):

- Score a small bundled set of known-good and known-bad reference images/clips per declared task type
- Verify the analyst's per-axis scores separate the buckets (known-good ≥ threshold, known-bad ≤ threshold)
- Verify required/forbidden element detection on examples that contain / don't contain those elements
- Log results to `output/<run-id>/evaluator_calibration.json`

This is a **warning, not a halt**. A trusted-only evaluator below the recommended capability tier logs:

> VisualAnalyst endpoint passed calibration with reduced separation (known-good mean 0.62, known-bad mean 0.41; recommended ≥ 0.3 spread, observed 0.21). Expect noisier scores; consider raising `seed_replicas`, tightening anchor language in axis descriptions, or upgrading the trusted multimodal endpoint.

The user can choose to proceed or address it. Suppressing this check is a config flag, not a default.

## What stays structured regardless of model strength

These are not guardrails — they're system infrastructure. Strong models do not erode the case for them.

- **Typed artifacts at every role boundary.** Schema retry on the role's own output. The system needs to be auditable and chainable; "the model can probably structure this" is not the bar.
- **Mechanical proposer precheck.** Models still typo YAML, reference unavailable models, accidentally renumber node IDs. The check is cheap, deterministic, and doesn't depend on model strength.
- **Runner / evaluator / router separation.** Don't let an agent decide whether a run happened. The runner emits raw evidence; `has_comparable_output` dispatches; the plugin evaluator scores; the agent evaluators interpret. (PRD-locked.)
- **Seed replicas + dedupe + seed_strategy + replica_instability.** Stochastic generation variance is real; this is experimental design, not scaffolding.
- **Per-segment evidence on video.** A frontier VLM can describe a video, but the planner needs *temporally localized* evidence to act on (motion onset failure ≠ ending drift). Segment data is a contract.
- **Output-space constraint** *primarily at the analyst's prompt* (where the prose originates), with the optional Output transform as a user-shaped boundary. Not a schema regex check.
- **Output transform's pass-through merge.** The system-enforced invariant on numeric/enum/structural-id fields stands regardless of what the user's transform agent does.
- **Trust audit log.** Per ADR-0013. Always-on; one record per LLM call across all roles and adapter-internal `typed_call` sites (role, endpoint, `endpoint_tier`, whether output was scrubbed). The forensic surface confirming frontier roles only ran on the frontier tier and evaluator outflow was scrubbed, plus the lightweight signal for which roles burn out.
- **Debug capture.** Per [ADR-0014](adr/0014-debug-capture-facility.md). Opt-in per role; full prompt + raw pre-`post_process` model output for model-fit investigation. Captures are always trusted and never re-read by any role.

## What we relax with strong models

- **No alignment agent before the runner.** The proposer self-attests in its `rationale` prose; the success_evaluator independently judges post-hoc (as `lesson` / `success_summary` prose). The pre-runner blocking-or-advising alignment role stays Future per current `agent-design.md`.
- **No subagents in front of the planner.** Frontier model + extended thinking + chain commits in context outperforms a graph that fragments synthesis. Retrieval / sub-roles enter only when context pressure or repeated stagnation is observed.
- **Mutation taxonomies are labels, not cages.** The strategy taxonomy and the mutation ladder are shared prompt vocabulary the planner folds into `change_strategy` / `hypothesis` prose — not typed `ExperimentPlan` fields (optimus's plan schema has neither, per ADR-0016). The planner is not constrained to a state machine over them.
- **Schema captures durable facts; prose carries causal explanation, uncertainty, and nuance.** Don't try to enum-code "why this hypothesis matters." Do enum-code "what kind of result this was."
- **Proposer alignment self-check is prose, not a separate reasoning step.** The proposer folds it into its `rationale` / commit message; we do not invoke a separate "self-check" call.

## Empirical-first stance

Model and threshold choices in this doc — specific tier mappings, escalation thresholds — are pinned from the lightest plausible defaults and tuned from real chains. We don't pin from speculation; we ship the lightly-structured version, run a real chain or two, and let debug captures + audit logs answer. The schemas and contracts are the durable parts; the model and threshold choices around them are tunable.

## Open questions

1. **Tool use shape for the proposer.** Provisional: single-call interleaved tool use. Optimus's `ProposerResult` is `{rationale}` only (ADR-0016), so the inspection trace and alignment self-check are prose discipline inside `rationale`, not typed output fields — the diff on disk is the source of truth for what changed. Escalate to `staged_graph` only on the documented triggers. *Lean confident; lock once we have evidence from a working loop.*

2. **Bundled frontier model vs. per-role specialization within the non-trusted bundle.** Provisional: bundle the two non-trusted roles (planner, proposer) on one `frontier_reasoner`; pick per-role only when evidence shows one provider is meaningfully better at a specific role's work. *Lean confident; revisit on evidence.*

3. **Proposer critic escalation policy.** The critic is local/trusted (§ Trust topology), so escalation is within the trusted tier. Provisional rule: `trusted_reasoner` default, with a heavier prompt persona engaged when `template.json` changed, the planner's `change_strategy` prose calls for a high-level structural mutation, mechanical objections are non-empty, or there was a prior proposer-check rejection on the same iteration. The exact trusted-reasoner choice is empirical — needs comparison runs. *Open on the specific model.*

4. **VisualAnalyst per-segment parallelism threshold.** Default `media_pipeline` is sequential per-segment. Parallelism is an escalation. The trigger thresholds (video duration, segment count, token cost) are guesses. *Open on the numbers; needs measurement.*

5. **Description re-injection for the user reading their own history.** The chain history (commit envelopes) doesn't carry trusted axis descriptions or trusted-variable values. The user reading their own chain history may want a tool that re-injects descriptions/values from the trusted sidecar to make history readable: `comfy-opt history --decrypt`. *Open on whether to ship this MVP. Lean: yes, cheap and high-utility; trusted-side-only operation.*

## ADRs to graduate

The load-bearing schema-touching pieces become ADRs:

- **ADR: role execution modes.** The `mode:` enum, bundle pattern within trust groups, escalation conditions per role, panel-review caveat.

The per-role taxonomy ADRs (planner strategy, mutation ladder, success classification, failure responsibility) are owned by [`agent-design.md`](agent-design.md) and ADR-graduate from there.

## PRD impact

The mechanism touches several PRD modules:

- **`goal_schema`** — partition into `Goal` (non-trusted) + `TrustedGoal` (trusted-only). Sidecar loader. Cross-validation that referenced trusted-variable names resolve. Per-pin `trusted: true` flag on `pinned_inputs`.
- **Surface yaml grammar** — `{{trusted_variable_name}}` token primitive in string fields; per-field `trusted: true` marker.
- **`runner_script` (assembler)** — substitution pass between merge and submission, inside the trusted boundary.
- **`comfy-opt import`** — scaffolds `goal.yaml` + `goal.trusted.yaml` (template); writes `.gitignore` entries for the trusted sidecar **and** `output/` (raw media, trust audit log, and debug captures hold resolved trusted content and must never enter chain history); generates the trusted-content skill mounted on every trusted-only role.
- **`core/scaffold_check`** — verifies referenced trusted-variable names resolve.
- **`output_transform`** — composes its prompt through `skills.yaml` like other entries (per-layer include/exclude, no bracket); receives trusted-content awareness via the generated skill mounted as a system-default addendum.
- **Manifest** — endpoint declarations and per-role endpoint assignments (`role_endpoints`); no `accepts_trusted` flag (tier is implied by role assignment).
- **Chain-start log** — records the SHA of the loaded trusted partition; renders trusted-content placeholders (`[trusted: <name>]`) for non-terminal output destinations.
- **Failure classification table** — Output-transform scrubber failure as a chain-Halt (raises `TransientCallError`); no separate trust-violation halt class (trust is structural, no runtime mismatch to detect).
