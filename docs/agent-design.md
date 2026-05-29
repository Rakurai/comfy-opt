# Agent Design (companion to PRD.md)

Design notes for the six LLM-driven roles comfy-opt contributes to optimus. The PRD locks the *protocol contracts* (schemas, router seam, file layout, MCP allowlists, scrubber boundary). This doc covers the *content* — what each agent reads, what it produces, the prose-level rules that make the closed loop actually optimize a ComfyUI workflow — and is iterated alongside implementation.

## Status

Draft. Promote sections to ADRs as decisions stabilize. Not gating PRD adoption; the adapter spec stands without these answers, with role prompts as stubs.

## Why a separate doc

Two concerns were mixed in the early PRD:

- **Adapter concern (in PRD.md):** technical conformance with optimus. Mechanical, testable in isolation, would still need to exist if the agents were stubs.
- **Agent-design concern (this doc):** what makes the loop *work* on a ComfyUI workflow — mutation strategies, failure-pattern recognition, judgment of whether a hypothesis paid off. Deeply ComfyUI-aware, mostly prose-shaped, evaluated through smoke tests and real runs.

The split reflects who edits what. The agent layer (`comfy_opt/skills/`, role prompt addenda, domain markdown) is the user-facing surface for tuning the optimizer's *behavior*. The adapter is system code most users should never touch. PRD § "User-editable layer vs. system core" sketches the package-layout consequence; the composition mechanism — non-negotiable system chunks + default user-editable chunks + user addendums — is an open design question tracked below.

## Topics to nail down

### Per role

- **patch_proposer** — mutation-strategy taxonomy; surface-vs-template editing guidance; when structural changes beat value tweaks; MCP-tool usage idioms (`get_node_info` before writing a value, etc.); working with the `RepairContextProvider` injection.
- **validator** — objection taxonomy and severity rules (`high` blocks, lower severities advise); ComfyUI-flavored structural-mutation policy; freeze-list violation prose; explicit reference to the post-#12 `diff-reader` skill (`read_diff`, `list_changed_files`) so the agent uses optimus's existing tools rather than improvising.
- **success_evaluator** — commit-envelope shape: axis-level strengths/weaknesses, preservation candidates, what counts as a "win worth keeping"; summarization rules over `MediaAnalysisResult`.
- **failure_evaluator** — `repair` vs `revise` judgment heuristics; ComfyUI failure-pattern catalog (rejected node, missing model, OOM, timeout, decoded-but-broken output); evidence-weighting rules; the single judge of failure-path responsibility.
- **experiment_planner** — lever-axis mapping; reading `lessons.md` and `failed_directions.md`; coordinating across surface files; deciding when to revise a hypothesis vs. extend it.
- **memory_summarizer** — outcome-specific extraction rules (`success` → `lessons.md`, `revise`/`abandoned` → `failed_directions.md`); ComfyUI-flavored vocabulary; what a future planner finds useful at a glance.

### Cross-cutting

- **Output-space discipline.** Plugin evaluator describes observable media problems only — never workflow language. Mechanical enforcement is a regex blocklist (PRD-side); prose discipline (what `improvement_pressure` *should* say to be useful) is design-side.
- **`MediaAnalysisResult` content.** Axis sets per task type; segment-score interpretation; structured `issues` / `positive_traits` / `detected_elements` shapes.
- **Goal-spec semantics.** What `required_elements` / `forbidden_elements` / `style_targets` mean to a VLM in practice; how `priority_weights` should shape the primary metric.
- **Skills tree organization.** Vendored domain knowledge re-curated per role; role-specific vs. cross-cutting; attribution and re-curation cadence.
- **Composable prompt architecture.** Non-negotiable system chunks (the things that keep the system correct — scrubber boundary discipline, output-space rule, freeze enforcement) vs. user-editable defaults vs. user addendums. Layering rules, file conventions, deployment story all TBD.

### Raw material moved from PRD.md

Preserved here for re-shaping into role-by-role design prose; not authoritative in this form.

- *Goal spec content (legacy stories 8–11).* User writes `goal.yaml` with required / optional / forbidden elements, style targets, video targets; declares `task_type` to select metrics and prompts; can pin specific node parameters.
- *Segmentation (legacy story 23).* Video scored per `(start, length)` window; agents need to surface segment-level evidence to the planner.
- *Output-space critique (legacy story 26).* Plugin evaluator's `improvement_pressure` (and similar VLM prose) describe problems, not fixes.
- *Failure evaluator (legacy story 29).* Reads `RunnerOutput` (rejection messages, runtime logs, missing-output evidence, partial artifacts) and decides `repair` vs `revise`.
- *Proposer tools (legacy stories 30–31).* Lists nodes and which surface file controls each; queries live ComfyUI `/object_info` for input names, types, valid choices.
- *Validator content (legacy story 32).* Knows the freeze list, surface yaml schema, and structural-mutation policy; inspects `git diff <parent>..HEAD`; checks frozen pairs untouched, structural mutations consistent, referenced models/nodes exist.
- *Success evaluator (legacy story 33).* Reads structured `MediaAnalysisResult` plus prior history; describes what worked and what to preserve.
- *Memory summarizer (legacy story 34).* ComfyUI-flavored prompt addendum for axis-level evidence, failure patterns, surface-yaml editing pitfalls.

## Open design questions

- How verbose should the validator's adversarial agent be — severity-tagged objections only, or full reasoning trace?
- Does the failure_evaluator carry a `confidence` on its `repair_target`, and does the runner threshold on it?
- Memory_summarizer: per-iteration summary, or periodic compaction across the chain? What triggers compaction?
- VisualAnalyst contact-sheet sizing: 4 frames per segment is the MVP heuristic; what's the upgrade path as videos lengthen and VLM token costs bite?
- Skill loading and composition: how do user addendums layer over vendored defaults? File-suffix convention (e.g. `*.user.md`)? Frontmatter merge rules? Hard-overrideable vs. append-only sections?
- How do role prompts surface the *existence* of user-edited skills to the agent without leaking implementation detail?
- Deployment: where does the user edit prompts/skills — in the installed package, in a project-local override directory, or both?
