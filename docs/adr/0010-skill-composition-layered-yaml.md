# Skill composition: layered `skills.yaml` with frontmatter-discriminated entries

Each of comfy-opt's four primary LLM-driven roles (`patch_proposer`, `success_evaluator`, `failure_evaluator`, `experiment_planner`) needs a prompt that mixes (a) load-bearing mechanics that keep the system correct, (b) ComfyUI domain knowledge, (c) workflow-specific guidance, and (d) experiment-specific tuning. The **Proposer critic** (per ADR-0004) consumes the same composer for its addendum + context provider but is not a peer role — it ships a single prompt file (`comfy_opt/skills/system/proposer-check-rules.md`) loaded into the critic's addendum, not into the layered `skills.yaml`. The Output transform (ADR-0007) is its own user-supplied prompt, also outside `skills.yaml` but loaded under the same chain-start, no-hot-reload rule. These come from different authors with different trust levels and edit cadences. The composition mechanism we choose determines how visible the resulting prompt is, how reliably the load-bearing parts survive user customization, and how natural the editing surface feels.

The decision: **four user-visible layers (system defaults → global → workflow → experiment), each declared by a `skills.yaml` with per-role `include:` / `exclude:` lists, bracketed by per-role `system-preamble.md` / `system-postamble.md` files that cannot be excluded.** Entries are markdown files; frontmatter with a `name:` field marks the entry as a **named skill** (rendered as a labeled, discoverable item in the prompt), absence of frontmatter marks it as a **prompt addendum** (spliced as inline text). The full mechanism is specified in [agent-design.md § Skill composition](../agent-design.md#skill-composition); this ADR records why this shape over its alternatives.

## Why

- **Layers match the lifecycle.** Optimus optimizes one thing per repo; comfy-opt's "one thing" is a ComfyUI workflow; experiments are git branches. Having layers at *system / user-global / workflow / experiment* mirrors the natural ownership boundaries — system defaults ship with the package, global is "across all my workflows," workflow is "for this paint-style project," experiment is "for this hypothesis I'm chasing." Each layer has an obvious owner and a natural git scope.

- **`include:` / `exclude:` over a free-form prompt template.** A template-with-variables model (or jinja-with-injection-points) gives more expressive power but turns the role prompt into a debugging black box: one `{{ user_addenda }}` placeholder, content sprawling across files. The list-of-files model means the composed prompt is mechanically a concatenation of named files, every one inspectable, every one labeled with its source layer in `comfy-opt skills show`. Debuggability beats expressiveness here — when an agent does something surprising, the user needs to see what it read.

- **Frontmatter as the discriminator between skill and addendum.** A skill is something the agent might *consult* — a named, listable handle ("comfyui-core," "wan-t2v-video"). An addendum is operating reality — text spliced into the prompt body that shapes how the agent works without offering itself as a menu item. The two have different prompting characteristics: skills work best as a labeled section the agent can survey; addenda work best inline. Keying off `name:` frontmatter means a skill author opts into "this is a discoverable thing" by writing one yaml block; everyone else gets the lighter-weight "drop a markdown file in" path.

- **Mechanism rules belong as addenda, not as named skills.** Output-transform contract, freeze-list contract, observation-space discipline, no-quality-gates — these are operating constraints, not optional knowledge. If they appear as named skills, the agent perceives them as choices ("should I apply the output-transform contract this iteration?"); as addenda, they're part of the operating reality the agent can't elect out of. Same content, very different agent experience. The rule lives in the system-default include list and renders inline, which means it's still inspectable (the user sees it in `comfy-opt skills show`) and excludable (the user *can* drop it from a layer with explicit cost) — but not menu-shaped.

- **Per-role bracketing is non-overridable for what genuinely is non-negotiable.** Role mandate ("you are the patch_proposer; you read these files; you produce this output shape"), schema enforcement, files-read — these can't be excluded without breaking the system. Putting them in `system-preamble.md` / `system-postamble.md` outside the layered include list means user customization can't accidentally silence them, and there's no "is this excludable?" flag to maintain on every system entry.

- **Workflow scope = repo, experiment scope = branch — same file path, branch-scoped.** The workflow's `clo/skills.yaml` and the experiment's `clo/skills.yaml` live at the *same path*; git branching gives experiments their own version. A fresh experiment branch is identical to trunk; the user edits on the branch when they want experiment-specific overrides. This means an experiment can't carry "trunk's skills.yaml plus my additions" except by editing the branch's file directly — which is the right answer for visibility (no implicit inheritance to reason about) at the cost of some duplication when many experiments want similar overrides.

## Consequences

- **Inspection is mandatory.** The user can't reason about composed prompts without `comfy-opt skills show <role>` and a run-start log of what was loaded. This is a CLI command we ship, not a future-work item — without it, the layering becomes opaque magic.

- **Naming is a contract.** A skill's `name:` is its identity for dedupe and override purposes — a later layer's skill with the same `name:` replaces an earlier one's content. Skill authors who change a skill's `name:` between versions break user includes silently. The `name:` field is part of the public contract, not just metadata.

- **Four pairs of bracketing files to maintain.** `system-preamble.md` + `system-postamble.md` per primary role, ~8 short files. Cross-cutting *mechanical* content (always-emit-JSON, schema-shape) gets duplicated where it applies; we explicitly chose duplication over a partial-include mechanism for the system layer because the count is small and the content rarely changes.

- **No hot-reload.** Composition runs once at chain start. Mid-chain edits to `skills.yaml` or skill files don't take effect until the next `comfy-opt optimize` invocation. Avoids "did the rule change between iteration 4 and iteration 5?" as a debugging concern.

- **Workflow-import does no auto-detection.** `comfy-opt import` writes a near-empty `clo/skills.yaml` (the system-defaults `roles:` map verbatim) plus a **Setup brief** (`AGENTS.md`) at the experiment-target root with concrete instructions for an LLM agent (or a careful user) to inspect `template.json`, identify the model family, and edit `skills.yaml`. We considered cheap pattern matching against a loader/sampler registry; rejected because the recommended user-facing flow is "use an agent as a CLI proxy" and any pattern table we write competes with what an agent would do better, while drifting against new model families we haven't authored entries for. No fallback, no half-baked guessing.

- **The four-layer model is a public contract.** Adding a fifth (e.g. "team-wide" between global and workflow) would force every existing `comfy-opt skills show` rendering to relayer; users with documented expectations about override precedence would be surprised. The number of layers is itself part of the design we're committing to.

## Alternatives considered

- **Jinja template per role with injection points.** More expressive — the user could shape exactly where their content lands. Rejected: opacity. The composed prompt becomes hard to inspect, and the load-bearing system content can be silenced by an empty injection without the user noticing.

- **Single flat `prompts.yaml` per role with `extends:` chains.** Simpler initially: each layer's `prompts.yaml` extends the previous one. Rejected: harder to express selective overrides ("keep all the system defaults but drop troubleshooting"). The `include` + `exclude` shape is more expressive at the same complexity.

- **Override-by-replacement (per-experiment `default.md` replaces package `default.md`).** Considered in an earlier iteration. Rejected because allowing users to silently replace shipped defaults makes "what is the agent reading?" a much harder question; layered include/exclude with explicit excludes makes the substitution visible.

- **No frontmatter discriminator; all entries treated the same way.** Rejected: erases the prompting distinction between "discoverable knowledge" and "operating constraint." The frontmatter signal is light to author and high-value at render time.

- **Drop the global layer for MVP.** Considered. Kept because it's near-free to implement (just another layer in the loop) and aligns naturally with "preferences across workflows." The cost is one extra layer in the inspection report.

- **Auto-create the global file on first import.** Rejected: pip post-install hooks are unreliable, and a never-edited global file just clutters `~/.config/`. Absent → treated as empty; users create only when they want preferences.

- **Content-addressed skill IDs (hash) instead of name+path.** More robust against name collisions, but loses readability in `skills.yaml` and in the inspection report. Names are part of the contract; we accept the burden of stable naming for the readability win.
