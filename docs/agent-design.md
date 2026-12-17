# Agent design

**Design draft for the pinned runtime.** Revisit these role and skill proposals with the SDK port. No suggested redaction or rendering mechanism here establishes safe use of confidential inputs.

Per-role *content* for the LLM-driven **Roles** comfy-opt contributes to optimus, plus the **Proposer critic** layer of the proposer check, the **VisualAnalyst** stage inside `evaluator.py`, and the **Output transform**. Covers what each role reads, what it produces, the prose-level rules that make the closed loop actually optimize a ComfyUI workflow, the per-role taxonomies (planner strategy, mutation ladder, success classification, failure responsibility), and the skill-composition mechanism that assembles each role's prompt. **Note on schemas**: the wire output of every framework Role is optimus's frozen schema (`ExperimentPlan`, `ProposerResult`, `SuccessAnalysis`, `FailureAnalysis`). The taxonomies below are **prompt content** that shapes each role's prose and is logged to `EvaluationResult.details` / `output_dir`; they are not typed wire fields. The one rich control-flow field that survives on the wire is `FailureAnalysis.repair_target`.

This document owns role content only. The trust topology that constrains each role's inputs, execution shapes, the optimus contract and failure classification are owned by the architecture document.

The draft role taxonomy includes four **primary Roles** (`patch_proposer`, `success_evaluator`, `failure_evaluator`, `experiment_planner`); one **Check** that is not a peer role (the **Proposer check**, comprising a mechanical **Proposer precheck** + an advisory **Proposer critic** layer); one **Downstream transform** that is also not a peer role (the **Output transform** on the two evaluators' outputs); plus the **VisualAnalyst** stage inside `evaluator.py`. Seven composition entries total. Memory is planner-internal state — the planner reads `prior_terminal` and chain history at iteration start; it is not a separate role.

## Status

Draft. The published software delivers only the visual analyst's fixed prompt (`analyst-1`) and its response schema, described under the VisualAnalyst entry. Skill composition, the primary-role content, the proposer check, the output transform and the setup-brief steps for families and skills are pending design: no composer, `skills.yaml`, `comfy-opt skills show`, role addenda, bracket files or generated trusted-content skill exists. Promote sections to ADRs as decisions stabilize. The adapter stands without these answers, with role prompts as stubs.

## Why a separate doc

Two concerns are kept apart:

- **Adapter concern (architecture):** technical conformance with optimus. Mechanical, testable in isolation, would still need to exist if the agents were stubs.
- **Agent-design concern (this doc):** what makes the loop *work* on a ComfyUI workflow — mutation strategies, failure-pattern recognition, judgment of whether a hypothesis paid off. Deeply ComfyUI-aware, mostly prose-shaped, evaluated through smoke tests and real runs.

The split reflects who edits what. The agent layer (`comfy_opt/skills/`, role prompt addenda, domain markdown) is the user-facing surface for tuning the optimizer's *behavior*. The adapter is system code most users should never touch. The architecture keeps role content in a package area separate from system code for that reason; the composition mechanism is locked below in § "Skill composition."

## Skill composition (pending design)

The prompt for every composition entry is assembled at chain-start by merging contributions from up to four user-editable layers. Seven entries compose: four **primary Roles** (with a system bracket), and three **non-primary entries** (without a bracket) — the **VisualAnalyst** stage, the **Proposer critic**, and the **Output transform**. The mechanism is shared; what differs is whether a system bracket wraps the user-editable middle.

### Lifecycle context

Optimus is a one-thing-at-a-time optimizer. comfy-opt's "one thing" is **a single ComfyUI workflow**. The directory the user initializes with `comfy-opt import` is the workflow's git repo; **experiments are git branches** within it. So the layering follows that nesting:

| Layer | Path | Created when | Scope |
|---|---|---|---|
| **System defaults** | (intrinsic, in `comfy_opt/skills/`) | always present | every run |
| **Global** | `~/.config/comfy-opt/skills.yaml` | optional; user creates if wanted | every comfy-opt invocation, every workflow |
| **Workflow** | `<workflow>/clo/skills.yaml` (trunk) | scaffolded by `comfy-opt import` | every experiment on this workflow |
| **Experiment** | `<workflow>/clo/skills.yaml` (experiment branch) | manual edit on the experiment branch | one experiment chain |

The workflow and experiment layers live at the *same path* (`clo/skills.yaml`); git branching gives experiments their own version. This means a fresh experiment branch starts identical to trunk; the user edits the file on the branch to add experiment-specific overrides. Trade-off: an experiment can't carry "trunk's skills.yaml plus my additions" except by literally editing the branch's file (which is what we want — visibility, no implicit inheritance gymnastics).

### Two kinds of inclusion, discriminated by frontmatter

Each entry referenced from a `skills.yaml` is a markdown file. The composer reads the file and branches:

- **Frontmatter with `name:` present** → **skill**. Rendered in a labeled "Skills available to you" section in the prompt; listable; discoverable to the agent as something it might consult or invoke. The agent sees a named handle.
- **No frontmatter** → **prompt addendum**. Spliced inline into the prompt body as a contiguous markdown block. Not announced to the agent as an option. Used for short workflow-specific notes ("prefer CFG tweaks before LoRA scaling on this paint workflow"), for system mechanism rules (output-transform contract, freeze-list contract, observation-space discipline, no-quality-gates), and for the per-role taxonomy contents (planner strategy, mutation ladder, success classification, failure responsibility, memory categories, score anchors, custom-node guardrail) that constitute operating reality rather than menu items.

The split matters for what the agent *experiences*: skills look like an option list it can consult; addenda are part of the operating reality. Mechanism rules and taxonomies belong in the latter — the agent shouldn't be deciding whether to apply the output-transform contract or which planner-strategy enum to honor.

### Skill frontmatter

Named skills carry frontmatter the composer reads:

```yaml
---
name: <slug, package-style or local>           # required, used for dedup and addressing
description: <one line, agent-readable>        # required, rendered in skills section
trusted: true | false                          # optional, default false
intended_task_types: [text_to_video, ...]      # optional, agent-readable hint
---
```

`trusted` marks a skill as carrying confidential content; the composer mounts such a skill only on **local-tier** roles (evaluators, analyst, output transform) and never on the **frontier-tier** planner/proposer, decided by role identity at chain-start. Hand-authored skills default to `false`; the auto-generated trusted-content skill declares `true`.

`intended_task_types` is a relevance hint for the agent ("this skill is only useful for `text_to_video`; ignore otherwise"). Optional, no enforcement.

### `skills.yaml` shape

Per entry, two ordered lists:

```yaml
roles:
  patch_proposer:
    include:
      - comfy-opt/domain/families/wan-t2v-video      # package-shipped skill
      - ./skills/our-paint-vocabulary.md             # workflow-local file
    exclude:
      - comfy-opt/domain/troubleshooting             # drop a system default
  experiment_planner:
    include:
      - ./skills/our-paint-vocabulary.md
  visual_analyst:
    include:
      - ./skills/our-aesthetic-anchors.md            # tighter score-anchor language for this workflow
  output_transform:
    include:
      - ./skills/our-stricter-redaction.md           # workflow-specific scrubber tightening
  proposer_critic:
    include:
      - ./skills/our-custom-sampler-legality.md      # workflow has a non-standard sampler
```

The map key is `roles:`, but it covers all seven composition entries — four primary Roles plus `visual_analyst`, `output_transform`, `proposer_critic`. Entries unmentioned in a layer contribute nothing from that layer.

**Path resolution:**
- `comfy-opt/<path>` → resolved against the package's `comfy_opt/skills/` (e.g. `comfy-opt/domain/comfyui-core` → `comfy_opt/skills/domain/comfyui-core.md`; `.md` extension implicit).
- `./<path>` or `../<path>` → relative to the directory containing this `skills.yaml`.
- Absolute paths and `~/<path>` → as-is.

**Exclude matching:**
- By package-style ID (`comfy-opt/domain/troubleshooting`) for package-shipped entries.
- By absolute resolved path for local entries.
- Bare basename (`troubleshooting.md`) matches any prior-layer entry whose resolved file has that basename. Convenient; tighten only if conflict bites.

### Composition algorithm

For each composition entry:

1. Start with the entry's **system defaults** (the package's intrinsic per-entry include list — the synthesized "always there" baseline; not a file the user can read directly, but inspectable via `comfy-opt skills show`).
2. For each layer in order — **global**, **workflow**, **experiment** — apply that layer's `roles[<entry>].include` (append, dedupe) and then `exclude` (drop matches from the accumulated list).
3. Read each remaining entry's file; partition by frontmatter into **skills** (named) and **addenda** (text).
4. **Trust enforcement**: mount `trusted: true` skills only on local-tier entries (evaluators, analyst, output transform), never on the frontier-tier planner/proposer — decided by role identity at chain-start. The design assumes a frontier prompt is structurally incapable of carrying trusted content.
5. Render. Four primary Roles get bracketed:
   ```
   <entry system-preamble.md>

   <each addendum, in include order, as contiguous markdown blocks>

   # Skills available to you
   <each skill, in include order, with its name and description rendered>

   <entry system-postamble.md>
   ```
   The three non-primary entries (visual_analyst, output_transform, proposer_critic) skip the bracket — addenda + skills section only. Their "system mechanics" (the adapter-owned prose-allowlist merge invariant for the transform; the legality remit for the critic; the contract with `evaluator.py` for the analyst) are architecture-locked and code-enforced, not prompt-shaped, so the bracket would either restate code invariants or invent prompt content.

**Dedupe rule:** skills dedupe by `name` (so a later-layer entry with the same `name:` replaces the earlier file's content). Addenda dedupe by resolved path.

### System bracketing files (primary Roles only, non-overridable)

Under this proposal each of the four primary roles would ship `comfy_opt/skills/roles/<role>/system-preamble.md` and `system-postamble.md` containing minimal mechanics: role mandate, schema enforcement reference, what files this role reads, what output shape it produces. These are loaded verbatim around the user-editable middle, never appear in any `skills.yaml`, and cannot be excluded. The bracket protects the role's core mandate from skill-layer drift.

Brackets stay minimal. Per-role *taxonomy contents* (planner strategy, mutation ladder, success classification, failure responsibility) are authored as system-default addenda, not baked into the bracket — that way a workflow can layer extra strategy guidance, override score anchors, or refine the failure-responsibility enum without fighting the bracket. The bracket carries the role's voice and stance ("you are the patch_proposer; your job is the minimal change that tests the planner's hypothesis"); the addenda carry the operational vocabulary.

Four pairs total (planner, proposer, success_evaluator, failure_evaluator). The non-primary entries (analyst, transform, critic) ship no bracket files.

Cross-cutting *mechanical* content (e.g. "always emit JSON matching this schema") is duplicated across pairs where it applies — duplication is cheap for the small file count and avoids introducing a partial-include mechanism for the system layer.

### Inspection contract (pending design)

`comfy-opt skills show <entry>` renders the composed prompt for that entry given the current workflow + branch state. The same report is logged at chain-start so each iteration's loaded skills/addenda/exclusions are visible without surprise:

```
Role: patch_proposer

System bracketing:
  preamble:  comfy_opt/skills/roles/patch_proposer/system-preamble.md
  postamble: comfy_opt/skills/roles/patch_proposer/system-postamble.md

Prompt addenda (spliced into prompt body):
  [system-default]  comfy-opt/system/output-transform-contract
  [system-default]  comfy-opt/system/freeze-list-contract
  [system-default]  comfy-opt/system/no-quality-gates
  [system-default]  comfy-opt/system/structural-mutation-discipline
  [system-default]  comfy-opt/system/mutation-ladder
  [system-default]  comfy-opt/system/inspection-trace
  [system-default]  comfy-opt/system/alignment-self-check
  [system-default]  comfy-opt/system/custom-node-guardrail
  [workflow]        ./skills/our-paint-vocabulary.md  (text addendum)

Skills (labeled section in prompt):
  [system-default]  comfy-opt/domain/comfyui-core
  [workflow]        comfy-opt/domain/families/wan-t2v-video
  [experiment]      ./skills/temporal-coherence-tactics

Excluded:
  [workflow excludes]  comfy-opt/domain/troubleshooting
```

#### Trusted rendering (pending design)

Entries that mount the auto-generated trusted-content skill (visual_analyst, proposer_critic, success_evaluator, failure_evaluator, output_transform) carry trusted values inside their composed prompt. The inspection contract is two-mode by output destination, not by command flag:

- **Terminal invocation** (`comfy-opt skills show output_transform` to a TTY) renders trusted values verbatim. The user invoking the command at their own terminal is in the trusted environment by definition; showing them the values they put in the sidecar is verification, not leakage.
- **Persistent log** (chain-start log written to `output/<run-id>/`, file-redirected output) renders placeholders: `[trusted: hero_product]`. Stable name, redacted value. The placeholder marker carries the variable's name so the reader knows it's a redaction, not a missing value.

Composition rendering knows each entry's trust posture because the trust enforcement check needs the same data; no new infrastructure.

### Workflow-import scaffolding (pending design)

Design for the skills feature. Import writes the goal scaffold, the bindings scaffold and a setup brief without the family and skills steps below; those join when the skills feature lands (see Setup brief in `docs/model.md`).

`comfy-opt import` is to write `clo/skills.yaml` with the system-defaults `roles:` map verbatim (no auto-detection, no family pre-selection); scaffolds `goal.yaml` and never a `goal.trusted.yaml` (the sidecar's existence opts into trust; its path is `.gitignore`d by default); and drops a **Setup brief** at `<experiment-target>/AGENTS.md` with concrete agent-targeted instructions for the next step:

- inspect `template.json` (class_types, sampler choice, model paths)
- identify the model family (wan-t2v-video, flux-txt2img, qwen, sd1.5/sdxl, etc.)
- choose `comfy-opt/domain/families/<family>` and add it to `roles.patch_proposer.include` and `roles.experiment_planner.include`
- draft `goal.yaml` (axes, weights, required/optional/forbidden elements)
- decide on confidentiality posture: opaque axis labels and trusted-variable references for sensitive content, or skip the trusted partition entirely
- if using trusted content, create `goal.trusted.yaml` holding axis descriptions, element descriptions, and a `trusted_variables` map
- optionally edit `policy.yaml` `platform_policy.tuning` to freeze parameters
- run `comfy-opt skills show <entry>` to inspect the composed prompt before optimizing

The brief commits with the rest of the scaffolded `clo/`. Setup is agent-assisted by design — the recommended user flow is "use an LLM agent as a CLI proxy" rather than direct CLI use, and any pattern-matching auto-detection we authored would compete with what an agent does better while drifting against new model families. No fallback, no half-baked defaults, no guessing.

#### Trusted-content skill generation (pending design)

When `goal.trusted.yaml` is present, `comfy-opt import` (and chain-start, on every run) generates `comfy_opt/skills/system/trusted-content.md` from the sidecar. The generated skill carries `trusted: true` frontmatter and the trusted-variables map plus per-axis trusted descriptions. The system-defaults `include` list mounts it on every local-tier entry: `visual_analyst`, `proposer_critic`, `success_evaluator`, `failure_evaluator`, `output_transform`. Frontier-tier entries (`experiment_planner`, `patch_proposer`) never include it — the composer excludes it by role identity, so a frontier prompt is structurally incapable of carrying trusted content.

The skill is regenerated only at chain-start. Mid-chain edits to the sidecar do nothing until the next chain.

### Layer creation, summarized

- **System defaults**: code-resolved per role; no file to create.
- **Global**: never auto-created. Absent → treated as empty. The user creates `~/.config/comfy-opt/skills.yaml` if they want preferences across workflows.
- **Workflow**: scaffolded by `comfy-opt import`; committed on trunk.
- **Experiment**: branch creates a copy by virtue of branching; user edits on the branch.

## Per-role content for the pinned runtime

The primary-role, proposer-critic and output-transform entries below are pending design. The VisualAnalyst entry is delivered in the form its shipped-prompt paragraph describes, and its addenda and video inputs are pending.

### patch_proposer (pending design)

**Reads:** the planner's `ExperimentPlan` (typed); current `template.json` + `surfaces/*.yaml` (with `{{trusted_variable}}` references preserved as opaque names); read capabilities (the node catalog, installed-model listing, the `comfy_workflow_inspector` skill, the ComfyUI graph-shape check); proposer-check **Feedback** on retry (precheck objections + critic prose appended); the `RepairContextProvider` injection on repair-loop attempts; post-Output-transform planner context. Trust posture: non-trusted; never sees trusted values.

**Produces:** optimus's frozen wire schema `ProposerResult = {rationale: str}` — the diff on disk is the source of truth for *what* changed, the `rationale` for *why*. The proposer edits the worktree directly (no patch artifact). The inspection trace and alignment self-check the prompt asks for are **not typed wire fields** (optimus has nowhere to put them); they are prose discipline folded into the `rationale`, with debug capture the surface for investigating a specific iteration rather than a per-iteration audit artifact. The commit message body is rendered framework-side from `rationale` + metrics. The `inspection-trace` and `alignment-self-check` addenda shape that prose; they do not back typed output.

**Proposed addenda** (system-defaults): `freeze-list-contract`, `structural-mutation-discipline` (prefer surface edits first; escalate to structural when relevant-axis surface tweaks have stalled across iterations), `mutation-ladder` (the 0–7 vocabulary shared with the planner, folded into `change_strategy` prose — not a typed field), `inspection-trace` (what to recount in the rationale and when a scope was so small no inspection was warranted), `alignment-self-check` (the discipline of honest "scope crept" admissions in prose), `custom-node-guardrail` (level 7 only when explicitly authorized + existing nodes searched + load validation present).

**Quality of the proposed change is the proposer's responsibility** — its model + prompt + tools must produce sensible changes; the proposer-check does not check quality, only legality.

### experiment_planner (pending design)

**Reads:** `prior_terminal: IterationTerminal | None` from `IterationInput` (the most recent iteration's terminal); chain history of post-transform commit envelopes via the framework's history accessor; current goal hosted partition (axis labels + weights + structural fields, no descriptions); current surface configuration; runner and evaluator signals (the `bimodal` flag of `details["instability"]`, `seed_strategy`, and a clamped-seed warning that is pending design); the prior success evaluation's `hypothesis_tested` judgment (read from chain history / `details`, not a typed wire field). Memory is planner-internal state — the planner renders `prior_terminal` and chain history into prompt-ready form inline; there are no separate memory files to read. Trust posture: non-trusted; never sees trusted axis descriptions or trusted variable values.

**Produces:** optimus's frozen wire schema `ExperimentPlan = {hypothesis, target_surfaces, change_strategy, expected_impact, stop_recommendation, stop_reason}`. comfy-opt does **not** own this shape. The strategy taxonomy, target/preserve axes, expected signal, and requested mutation level are **not typed fields**: the planner folds them into `change_strategy` / `hypothesis` prose (and `target_surfaces` for the surfaces it intends to touch), and anything the next planner must re-read is written to `EvaluationResult.details` / `output_dir`. `stop_recommendation` / `stop_reason` are the planner's halt signal.

**Proposed addenda** (system-defaults): `planner-strategy` (the eight-value vocabulary and when to use each, folded into `change_strategy`), `mutation-ladder` (the 0–7 vocabulary, shared with the proposer), `no-quality-gates` (the lens-locked discipline), `signal-reading` (how to read the clamped-seed warning, the `bimodal` flag, `hypothesis_tested == "no"`).

#### Planner strategy taxonomy

Shared prompt vocabulary the planner names in its `change_strategy` prose — **not** a typed enum on `ExperimentPlan` (optimus's plan schema has no `primary_strategy` field). Nothing branches on it; it is reasoning scaffolding (load-bearing for weaker trusted-tier-adjacent reasoning) and a shared vocabulary with the mutation ladder.

```
recover     — fix the prior committed bad direction (named "recover" to avoid collision
              with FailureAnalysis.repair_target which means "loop within iteration")
isolate     — test one suspected lever while holding others stable
exploit     — strengthen a promising trait from the last successful iteration
explore     — try a meaningfully different direction after local stagnation
revert      — proposer undoes a specific recent change within current HEAD (optimus does
              not currently support branching from older parents)
escalate    — move to a higher mutation level
ablate      — remove or weaken a suspected harmful conditioning component
stabilize   — reduce variance across seed replicas
```

`preserve` is *not* a strategy — preservation is a constraint on whatever experiment is running, not an experiment itself; the planner names the axes to hold steady in its `change_strategy` prose. Parent selection (`branch_from`) is reserved for when optimus supports it; for now, `revert` is proposer-level undo within HEAD.

#### Mutation ladder

Shared prompt vocabulary the planner and proposer both fold into their `change_strategy` / `rationale` prose — not a typed field. The ladder ships as a system addendum loaded by both (they share the meaning).

```
0  no-op / inspect / explain
1  prompt + negative-prompt edits
2  scalar parameter edits (CFG, steps, denoise, seed policy, frame count, resolution)
3  model-strength edits (LoRA weights, control/reference strengths)
4  model selection edits (checkpoint, VAE, LoRA choice)
5  rewire existing nodes
6  add/remove installed nodes
7  custom node creation
```

Level-4 carries a risk note: same-family swaps (one SDXL checkpoint to another) and cross-family swaps (SDXL → Flux) are both numerically level 4, but cross-family swaps invalidate far more surrounding configuration (sampler choice, CFG range, prompt phrasing). The addendum carries this as prose; we don't split the level.

### success_evaluator (pending design)

**Reads:** `EvaluationResult` (per-axis aggregates, output checks, `details["instability"]`, `seed_strategy`, `replica_count`); the prior commit's plan (for `hypothesis_tested` judgment); the diff; recent prior success evaluations (from chain history); goal trusted partition (axis descriptions, element descriptions). Trust posture: local tier.

**Produces:** optimus's frozen wire schema `SuccessAnalysis = {lesson, success_summary}` — two prose strings. comfy-opt does **not** own this shape. The richer interpretation the prompt asks for (axis-summary, strengths/weaknesses, preservation candidates, an honest `win_worth_keeping`, `hypothesis_tested`, the `classification` category) is **not typed wire output**: it is shaped into the `lesson` / `success_summary` prose by the addenda below, and anything the next planner must re-read is written to `EvaluationResult.details` / `output_dir`. None of it is branched on mechanically — `derive_best_experiment` selects on `aggregate_metrics` + `outcome`, both framework-owned.

**Proposed addenda** (system-defaults): `output-transform-contract` (its prose may be scrubbed at the local → frontier boundary), `success-classification` (the classification taxonomy + relationship with `hypothesis_tested`, as prompt guidance the agent folds into its prose), `replica-instability-reading` (how to use `bimodal` and `worst_axis_spread`), `partial-replica-handling` (interpreting a `replica_count` whose decoded or scored count is below the total), `no-quality-gates`, plus the auto-generated `trusted-content` skill.

#### Success classification

A prompt taxonomy (not a wire enum) the success_evaluator uses to characterize the result inside its `success_summary` prose and to inform what it writes to `details`:

```
clear_improvement      — primary and target axes improved, no major preservation regression
mixed_tradeoff         — target improved but important preserve axis regressed
no_signal              — clean execution, low variance, no meaningful metric movement
inconclusive           — evidence quality insufficient (partial replicas, evaluator uncertainty,
                         noisy VLM, conflicting segment signals); distinct from no_signal
regression             — target or primary metric worsened
unstable               — replica spread high; median may hide bimodal distribution
invalid_test           — proposer changed too many levers / didn't implement the hypothesis
local_optimum_signal   — repeated nearby changes no longer improving target axes
```

`inconclusive` exists separately from `no_signal` so the success_evaluator isn't forced to choose between "clean run, no movement" (planner reads as "lever exhausted") and "evidence is muddy" (planner reads as "rerun with more replicas before pivoting"). Different next-iteration responses, different signal.

`hypothesis_tested` and `classification` are orthogonal judgments. The first is "did the proposer exercise the planner's hypothesis?"; the second is "what kind of result is this?" `invalid_test` typically co-occurs with `hypothesis_tested == "no"` but the two are judged independently. Both are prose/`details` signals the next planner reads via chain history — neither is a typed wire field.

The instability summary's `bimodal` flag (plugin-evaluator-deterministic) is read as input; the success_evaluator decides whether to elevate it to `classification: unstable` (it might also see a clean median trend across enough replicas to override).

### failure_evaluator (pending design)

**Reads:** `RunnerOutput.artifacts.comfy_error`, runtime stderr, partial artifacts, the diff, the planner's plan, goal trusted partition. Trust posture: trusted-only.

**Produces:** optimus's frozen wire schema `FailureAnalysis = {diagnosis: str, repair_target, repair_direction, revise_direction}`. The one control-flow field comfy-opt depends on is `repair_target ∈ {repair, revise}` — it *is* the router branch and it survives on the wire. The failure-class category, the responsibility category, and any `confidence` are **not wire fields**: they are prompt taxonomies that shape the agent's `diagnosis` prose and inform its `repair_target` / `repair_direction` choice, and they are logged to `details` / `output_dir` for audit. Nothing branches on them mechanically.

**Proposed addenda** (system-defaults): `output-transform-contract`, `failure-responsibility` (the responsibility taxonomy + orthogonality to the failure-class category, as prompt guidance), `repair-vs-revise` (judgment heuristics for the `repair_target` routing decision — the one field that matters mechanically), `comfy-failure-patterns` (rejected node, missing model, OOM, timeout, decoded-but-broken output catalog), `no-quality-gates`, plus the auto-generated `trusted-content` skill.

#### Failure responsibility taxonomy

A prompt taxonomy (not a wire enum) the failure_evaluator uses to ground its `diagnosis` prose and its repair-vs-revise judgment:

```
proposer_misimplementation       — proposer wrote a syntactically/legally bad change
planner_bad_hypothesis           — the plan itself was the problem
unavailable_asset_selected       — proposer chose a model/LoRA/node that exists in catalog
                                   but isn't installed locally; distinct from environment_fault
environment_fault                — ComfyUI down, MCP crashed, GPU unreachable; not the chain's fault
workflow_incompatibility         — graph shape valid but ComfyUI rejected the combination
                                   (e.g. sampler doesn't support this scheduler)
resource_limit                   — OOM, disk full, timeout
media_decode_failure             — generation completed but output isn't readable
unknown
```

`unavailable_asset_selected` is separate from `environment_fault` because the responsibility split matters: the first is the proposer's job to repair (the agent should choose `repair_target: repair` and name an installed asset in `repair_direction`); the second is a setup problem the user must fix. The responsibility taxonomy is orthogonal to the failure-class taxonomy (what failed vs. who is responsible) — both are prompt-side reasoning aids that the agent distills into its single `diagnosis` string and its `repair_target` choice, neither is a typed wire field. Mapping against the runner failure phases drives which `comfy_error.phase` values steer the diagnosis.

### VisualAnalyst (non-primary entry; shipped prompt delivered, addenda pending)

**Reads:** one image (sampled frames and segment metadata would join it for video, which is pending design) + the analyst's view of the goal: each axis and each element with its description, the trusted description when the sidecar holds one. Which list an element belongs to is withheld, so a detection reports what is visible rather than what the goal wants. Trust posture: local tier.

**Produces:** a critique matching a response schema built from the view: `axes`, keyed by every axis name, each `{score, rationale}`; `elements`, keyed by every element name, each `{detection, note}` with `detection` one of `present`, `absent`, `not_judged`; `issues` and `positive_traits`, lists of short strings; and one `improvement_pressure` string. `not_judged` is for an element the image does not let the analyst decide, such as one too small, cropped or occluded to tell; it is not a hedge for low confidence. Every prose field describes observable media only.

**Shipped prompt (`analyst-1`).** Until skill composition is built, the analyst's prompt is fixed system text in `comfy_opt/skills/system/visual-analyst.md`, which carries the observation-space discipline, the score anchors and the detection rule, followed by a user message listing the axes and elements with their descriptions and the image inline. The version names the system text, the rendering of the view and the response schema together, so a change to any of them is a new version. The call asks for temperature 0. When composition lands, this content becomes the `observation-space-discipline` and `score-anchors` addenda.

**Proposed addenda** (system-defaults): `observation-space-discipline` (analyst-only — describe observable media; never workflow language), `score-anchors` (the 0.00–1.00 scale plus per-axis-type variants — highest-leverage scaffold because the VLM is the weakest link), plus the auto-generated `trusted-content` skill.

#### Score anchors

The installed visual analyst prompt defines shared score anchors so judgments remain comparable across calls, goals and iterations. Video-specific anchors remain a proposal for segment scoring.

### Proposer critic (non-primary entry; pending design)

**Reads:** diff + mechanical precheck objections + freeze list + commit message + `comfy_workflow_inspector` + ComfyUI graph-shape check output over the *assembled* workflow (surfaces merged, `{{name}}` handles substituted to trusted values — the only parseable form). Does **not** read goal axis weights or analyst output (legality, not strategic value or quality). Trust posture: local/trusted — the graph-shape check needs the substituted workflow, so the critic runs on the local tier and reads it directly; its adversarial value is preserved through a distinct prompt persona.

**Produces:** free prose appended to the mechanical findings — bullet-listed objections in the proposer's idiom. No structured output, no schema retry, no own burnout. The proposer reads the combined block as **Feedback** on retry.

**Proposed addenda** (system-defaults): `proposer-critic-rules` (the legality-only remit + appended-to-precheck format), `comfyui-legality-vocabulary`.

The check's remit is **legality only**. Quality is the proposer's responsibility; alignment with the planner's hypothesis is reserved for a future alignment agent (see § Future directions).

### Output transform (non-primary entry; pending design)

**Reads:** the agent-evaluator output it's transforming (optimus's `SuccessAnalysis` or `FailureAnalysis`). Trust posture: local tier — the boundary itself.

**Produces:** the same framework schema with the prose strings on an adapter-owned allowlist (`SuccessAnalysis → {lesson, success_summary}`, `FailureAnalysis → {diagnosis}`) rewritten to redact trusted content; every other field — including the control-flow `repair_target` / `repair_direction` / `revise_direction` — sourced from the original. The optimus schemas are plain strings, so the allowlist is adapter-owned (comfy-opt cannot tag prose fields on frozen schemas) and fails safe.

**Existence is derived, not configured**: the Output transform is a skill-composed prompt entry whose activation and redaction data come from `goal.trusted.yaml` through the generated `trusted-content` skill. Trusted content present → the skill mounts and the scrubber runs. No sidecar / no trusted content → identity (skipped). There is no user-authored mandate file and no `enabled` flag.

**Proposed addenda** (system-defaults): `output-transform-contract` (the schema-enforced merge invariant), plus the auto-generated `trusted-content` skill (the redaction pairs and optional sidecar scrubber notes). The schema-enforced merge protects the routing fields; the generated skill tells the LLM what to redact.

### Proposer check (not a Role; the proposer's check stage; pending design)

Two layers:

- **Proposer precheck** (mechanical layer) — builds comfy-opt-internal `ComfyObjection`s (closed `rule` enum, `target`, `evidence_refs`) from `policy.platform_policy.tuning` and `goal.yaml.pinned_inputs`, then down-projects each to optimus's wire `ProposerCheckObjection = {severity, message}`. **Severity does not gate** — optimus flattens any non-empty list into the proposer's Feedback and re-runs; there is no `high` blocks / `medium` advises / `low` logs routing (the framework has no such mechanism). Severity is presentation-only (render high-severity loudest in the message). The gate is binary: objections present → re-feed; none → proceed to the critic. Adapter hook: `proposer_precheck(diff_text, ctx)`.
- **Proposer critic** — described above as a non-primary composition entry.

### Cross-cutting

- **Output-space discipline.** Plugin evaluator describes observable media only — never workflow language. Primary enforcement is the analyst's own prompt (the `observation-space-discipline` addendum); the sidecar-derived **Output transform** at the agent-evaluator output boundary may also redact workflow-language leakage if the sidecar's scrubber notes call for it. There is no schema-load regex check on the analyst's critique.
- **Critique content.** Axis sets per task type; segment-score interpretation (video, pending design); the shapes of `issues`, `positive_traits` and element detections.
- **Goal-spec semantics.** What `required_elements` / `forbidden_elements` / `style_targets` mean to a VLM in practice; how normalized `Goal.axes[].weight` should shape the primary metric. Goal is partitioned into a non-trusted half (structural fields) and a trusted half (the descriptions, prompt, notes and style targets a sidecar holds), per the architecture's trust topology; element and axis names stay non-trusted labels.
- **Skills tree organization.** Vendored domain knowledge re-curated per role; role-specific vs. cross-cutting; attribution and re-curation cadence (open).

## Future directions (noted, not in MVP)

- **Alignment agent.** A second downstream layer after the proposer-check whose job is to check that the proposer's diff *aligns with the planner's prescription* — does the change pursue the hypothesis the planner laid out, or has the proposer drifted? Distinct from the proposer check (which is legality-only) and from the success-evaluator (which judges *post-hoc* whether the change paid off). MVP relies on proposer quality plus a cheap slice of this direction expressed in the success_evaluator's prose / `details` (`hypothesis_tested: yes|no|unclear` + rationale, as prompt-shaped output — not a typed wire field); the next planner reads it from chain history as a drift signal. The full alignment role — pre-runner, blocking-or-advising, before expensive replicas commit — is reserved for when the MVP signal demonstrates the proposer drifts often enough to warrant a per-iteration check.

## Open design questions

- How verbose should the **Proposer critic** be — short bullet objections only, or full reasoning trace? (No structured-output contract makes this a prompt-only call.)
- ~~Does the failure_evaluator carry a `confidence` on its `repair_target`?~~ Resolved: no. The wire schema is optimus's frozen `FailureAnalysis`; `confidence` is not a wire field and nothing thresholds on it. Confidence, if expressed at all, is prose in `diagnosis` / a `details` signal.
- **Online distillation cache for the planner.** Future work: an incremental cache the planner maintains over chain history (insights it has already extracted), with planner-owned interpretive supersession (the planner marks earlier insights as superseded by later ones via tool-use writes). MVP renders chain history fresh each iteration; the cache becomes necessary when re-projection cost or context fit becomes a constraint, likely in chains exceeding ~50 iterations.
- VisualAnalyst contact-sheet sizing: 4 frames per segment is the MVP heuristic; what's the upgrade path as videos lengthen and VLM token costs bite?
- Authored content of each system-default addendum named in this doc: `freeze-list-contract`, `structural-mutation-discipline`, `mutation-ladder`, `inspection-trace`, `alignment-self-check`, `custom-node-guardrail`, `planner-strategy`, `signal-reading`, `success-classification`, `replica-instability-reading`, `partial-replica-handling`, `failure-responsibility`, `repair-vs-revise`, `comfy-failure-patterns`, `observation-space-discipline`, `score-anchors`, `proposer-critic-rules`, `comfyui-legality-vocabulary`, `output-transform-contract`, `no-quality-gates`. Each is a markdown file in `comfy_opt/skills/system/`; the *content* is mostly drafted in this doc and in the relevant ADRs, but the prompt rendering is its own authoring pass.
- The content of each primary role's `system-preamble.md` / `system-postamble.md` (mandate, files-read, output schema reference). Brackets stay minimal per the Composition algorithm rule — taxonomies live in addenda.
- Authored content of the **Setup brief** template that `comfy-opt import` writes — concrete language for guiding an LLM agent through inspection / family identification / `clo/skills.yaml` editing / `goal.yaml` and `goal.trusted.yaml` drafting / confidentiality-posture review.
- Authored content of the per-family domain skills (`wan-t2v-video`, `flux-txt2img`, `qwen-*`, etc.) under `comfy_opt/skills/domain/families/` — vendored from the upstream plugin with upstream attribution after a license check.
- Skills tree organization: vendoring policy and re-curation cadence; do family skills carry a structured lever-to-axis mapping the planner reads as data, or is it prose for the planner to interpret?
