# Roadmap

As of 28 December 2026. The [product requirements](PRD.md) describe where comfy-opt is going: the Optimus domain plugin that equips agents to work in ComfyUI. Feature 1 has merged: `main` carries the plugin's description and Check, and the earlier adapter, in which the plugin drove ComfyUI itself through a Python facade, is gone. The documents that described it say so until feature 3 rewrites them.

## Route

Optimus commissions independent agents (proposer, builder, executor, observer, evaluator) and comfy-opt equips them with ComfyUI skills, instructions and configured MCP tools. Agents operate ComfyUI only through Artokun's MCP server (A1). Optimus's [plugin contract](https://github.com/Rakurai/optimus/blob/main/docs/plugin-contract.md) now covers this: a plugin implements `describe`, `guidance`, `check` and `observe` in both execution modes, adds `execute` only for hook execution, and declares per-role equipment. Agent execution requires `guidance`, `observe` and registration, and no plugin-side `execute`. Whether Optimus's runtime already runs it is for feature 2 to confirm against Optimus's `main`.

The change is a replacement with no dual support. Feature 1 retired the adapter: moving the Optimus pin to the merged contract broke it, and nothing needed it as a baseline any more. No earlier record, layout or adapter format is read afterward. Nothing uses comfy-opt yet, so `main` has no loadable plugin until feature 2 adds `guidance` and `observe` and registers it.

Work divides into three features:

| Order | Work | Outcome | Starts |
|---|---|---|---|
| 1 | Domain hooks (feature, [story](stories/domain-hooks/story.md)) | The description, settings schema and local Check work against Optimus's interface types. The baseline adapter, its import CLI, conversion code, scaffold probe, their tests and the `clo.platforms` entry point are removed. | Merged (#254, `a5c806d`) |
| 2 | Equip the agents (feature, [story](stories/equip-agents/story.md)) | Optimus loads the plugin in agent execution. The builder, executor, proposer, evaluator and observer have the skills, instructions and MCP connections to do their assignments, and `observe` answers `run` questions from the executor's report. It registers the plugin on the entry point. | Now, from `main` |
| 3 | Rewrite the documents (feature, tentative) | Architecture, model, operator proof, README, standards and skills guidance describe the new code. Until then the documents that describe the retired adapter say so. | After 2 |

Feature 2 builds on the plugin package feature 1 added. Feature 3 stays tentative: its scope depends on what feature 2 leaves in place.

The Optimus pin on `main` moves only when a merged feature needs a change on Optimus's `main`. Feature 1 moved it to Optimus's merged project-storage contract (`e21d2a2`), which also carries `execution` and `equipment`. Feature 2 moves it again only if it needs a later change.

### What the retired `plugin-cutover` feature leaves

The earlier feature planned a plugin that rendered through the facade. Three slices merged to its feature branch (never to `main`) and a fourth had only a design and red tests. The branch remains as a source to port from until feature 2 has taken what it needs; nothing on it is merged.

- **Carried into domain hooks, merged:** the plugin's Check and the settings schema.
- **Carried into feature 2:** the `run` measurement declarations and `observe` answers, narrowed to what the executor's report and the output files support. The evidence reader is not carried: Optimus's `ObservationRequest` supplies the report, and `observe` reads the files the report names.
- **Dropped:** the plugin's render loop, derived seeds and sampling, failure classification from the plugin's own runs, plugin-side cancel and serialized submission, and the observer client. The executor agent renders, Optimus sets limits and runs the observer, and the host stops work.
- **Input to feature 2's executor instructions:** slice 4's reading of the pinned server's `queue` tool. `cancel` interrupts whatever runs when no job is named, so an instruction to stop a job should name the job. The primer records it.

### What feature 2 takes from domain hooks

- **Settings.** `PluginSettings.sample_count` goes unless a concrete consumer establishes its necessity, because Optimus owns the sample count.
- **Sampling.** `single_realization` is reconsidered when agent sampling is implemented. The executor's discretion over randomness does not imply that only one realization is possible.
- **Questions.** An empty `row_kinds` is acceptable until measurements and question templates are introduced.
- **Maintenance.** Unused error serialization (`ComfyOptError.to_wire` and `details`) and the duplicate UI-format wording are retired during related changes.

## Open decisions

- **`COMFYUI_URL` default.** Optimus's description declares required environment names only, so the default `http://localhost:8188` belongs to the code that reads the variable. Feature 2 decides where it lives when it configures the MCP connection.
- **Upstream gaps.** Gaps in Artokun's server are recorded in the primer. Nothing is filed upstream without a new decision.

## Settled

- **The importer is retired** with the adapter in feature 1: its CLI, conversion code and scaffold probe go with it. The builder converts UI exports through MCP in the first change, with no replacement command or setup hook.
- **No plugin-side concurrency, cancellation or progress.** Optimus's Stop, deadlines and phase reporting cover them. The optional `cancel` and `execute_incrementally` hooks belong to hook execution, which comfy-opt does not declare.
- **No source spike or joint feasibility check.** The design no longer relies on action-level denial, host-recorded proof of submissions or a verification status, so no investigation gates feature 2. The facts the equipment configuration depends on, such as which actions the pinned server withholds under its restriction environment, are checked by feature 2 against its own configuration. They are marked unverified in the primer until then.
- **Product limits, guidance content and observer anchors do not wait for a comparison.** Optimus sets limits (X7). Feature 2 ships the guidance each role needs (D2 to D6) and the observer's anchors (B4). The role-guidance draft at `52f04ce:docs/agent-design.md` is input: only content that advises survives, and vocabularies Optimus's roles now own do not.

## Pending maintenance

Stale references to the retired adapter remain in the agent guidance (`AGENTS.md`, `CLAUDE.md`, `CONTEXT.md`), the coding and test standards, and the workflow primer, whose smoke-test and fake-client descriptions are obsolete (the existing validation policy stays). Correct them outside feature 2; feature 3 rewrites the documents that describe the code.

## Later work

- **Layout pass.** A separate step that arranges the UI copy of a workflow, possibly using an earlier UI graph as a placement reference. It changes placement only and leaves the recorded workflow, its diff and its execution unchanged. ComfyUI gives an opened workflow a fresh layout, so this is low priority and starts when an operator's need names it.

## Not planned

Reopen one when an operator's failure or need names it.

- **Further graph checks.** Unsupported graph constructs on a real import, video when a suitable workflow exists, and more checks as failures warrant.
- **Tuning observer answers.** Performance work beyond the anchors, after use shows what the observer's answers are worth.
