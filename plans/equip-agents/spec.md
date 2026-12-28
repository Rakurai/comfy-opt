# Equip-agents specification

## Source

- Story: [`docs/stories/equip-agents/story.md`](../../docs/stories/equip-agents/story.md), taken from `main` at `9e7996e` (28 December 2026); reconciled against `main` at `0865565`, which retires the baseline adapter inside domain hooks.
- Requirements: [`docs/PRD.md`](../../docs/PRD.md). The IDs the story cites (A1 to A4, B1 to B6, D1 to D6, V1, W2, X1 to X6, H9) are the acceptance reference. Optimus's plugin contract outranks the PRD.
- Optimus contract: `docs/plugin-contract.md` at Optimus `main`.

## Context

- Feature branch: `feature/equip-agents/main`, from `origin/main` at `9e7996e`, merged forward to `0865565`. Worktree: `.claude/worktrees/feature-equip-agents`.
- Slice plan: [`plan.md`](plan.md). At completion it is retained at `docs/stories/equip-agents/plan.md`.
- Builds on the `plugin/` package and the Optimus pin that [domain hooks](../../docs/stories/domain-hooks/story.md) leaves on `main`. Domain hooks merged to `main` (#254, `a5c806d`); the hold is lifted, and slices branch from the feature branch, which carries that merge (merged forward 28 December 2026).
- This feature edits neither `docs/PRD.md` nor the primer. A needed change goes to the project planner in a `For the project planner:` comment.

## Optimus runtime status (confirmed at intake)

Optimus `main` (`fdd970f`, 28 December 2026) does **not** run agent execution. `execution` and `equipment` exist only as types in `src/clo/models/plugin.py`, and no runtime code reads either. Optimus's architecture document says role equipment and the common execution report "are defined in the contract types only", and its roadmap schedules the builder, executor and observer in a later milestone.

Consequence for this feature:

- The plugin side (description, equipment, observation) is built and tested offline against Optimus's types and fixtures. Optimus's pin moves to its current `main` when slice 2 needs the execution and equipment types.
- Acceptance criteria 3 to 7 run against a live ComfyUI and need Optimus's agent runtime. They cannot pass until it lands, so slice 3 stays marked blocked and no stand-in substitutes for it. Optimus is not held. The project planner (28 December 2026) keeps the dependency on the first slice issue and the lead is told of the block.

## Scope

Everything in the story, split by whether Optimus's runtime is needed:

- **Offline, buildable now:** `observe` and the `run` measurement declarations (criterion 2), the description's agent execution and per-role equipment (criteria 1, 7 and 8), the MCP connection configuration, the role instructions and the `COMFYUI_URL` re-attribution, and registering the plugin on the `clo.platforms` entry point (roadmap, feature 2).
- **Live, waits for Optimus's runtime:** criteria 3 to 6, and the live check of criterion 7 against the pinned server.

## Settled decisions

- **Baseline is gone.** Domain hooks retires the adapter, import CLI, conversion code, scaffold probe and entry point (`main` at `0865565`). `comfy_opt.core.objective_metrics` no longer exists, so image measures use Pillow (or what the plugin already depends on), justified under A2, and nothing is ported from the baseline.
- **Port, don't carry.** From the retired `plugin-cutover` branch (`feature/plugin-cutover/main`, a source to port from, never a base): the `run` measurement declarations and `observe` answers, narrowed to what the executor's report and the output files support. Not carried: the evidence reader, the render loop, derived seeds and sampling, failure classification from the plugin's own runs, plugin-side cancel and serialized submission, and the observer client.
- **`observe` reads Optimus's `ObservationRequest`.** The report comes from the request, the images from the files the report names under the output directory. It answers once per applicable subject, treats zero and false as values, gives a reason for an answer it cannot take, and asks for no measurement when no question is asked (B1 to B3, B6).
- **Stop instructions name the job.** The pinned server's `queue` `cancel` interrupts whatever runs when no job is named, so the executor's instruction to stop a job names the job (primer, from `plugin-cutover` slice 4).
- **Unequipped.** Installation, process management, model downloads, training and destructive queue operations (story).
- **Guidance only where equipment leaves a gap (D1, A2).** Each retained responsibility names the capability of Optimus, the agent runtime or the upstream tools that does not already provide it.

## Slice 2 decisions

- **Optimus pin stays at `e21d2a2`.** `src/clo/models/plugin.py` there is identical to Optimus `main` (`fdd970f`): `DomainPlugin`, `Equipment`, `ToolConnection` and `execution` are all present. The only commits since touch documents. The pinned loader, `clo.adapters.registry`, resolves a `clo.platforms` entry point by name and instantiates it, but `load_adapter` then reads `platform_config_schema` and `platform_policy_schema`, which only the retired adapter contract has. Tests exercise the entry-point step alone; the gap is an Optimus matter.
- **Server release.** The connection pins `comfyui-mcp@1.3.0`, the release before the latest (`1.3.1`, 27 December 2026). The restriction mechanism was read from that package's `dist/tools/tool-surface-filter.js` and its action enumerations (see the primer); no live run has exercised it.
- **Restriction environment.** `COMFYUI_MCP_TOOL_ALLOW` names the nine tools (`create_workflow`, `get_workflow`, `list_local_models`, `upload_image`, `enqueue_workflow`, `queue`, `get_history`, `get_image`, `get_system_stats`). `COMFYUI_MCP_TOOL_ACTION_ALLOW` names exactly the allowed pairs (`get_system_stats` only with `stats`); no preset, no wildcard. Connection settings are `{"env": {...}}`; the server is named `comfyui`.
- **`COMFYUI_URL`.** Declared by name in `environment`. The code that builds the connection reads it from the process environment and supplies `http://localhost:8188` when unset. No other process variable, and no credential, enters the settings (F4).
- **Equipment.** Builder and executor get the connection and `comfy:comfyui-core`; skills that direct unequipped work (training, installation, downloads, panel and registry publishing) are never equipped. Guidance supplies the role instructions; `Equipment.instructions` stays unset, so each instruction has one home.
- **Responsibilities.** `comfy_opt.plugin.responsibilities.RESPONSIBILITIES` holds one record per skill, connection or guidance section: role, kind, subject, provider (`optimus`, `agent_runtime` or `upstream_tools`), the gap, and the text for a guidance section. `describe` and `guidance` derive from it (R7).
- **Sampling.** `describe` declares `seeded`: the executor draws further samples by varying randomness, so `single_realization` is retired. `sample_count` and `row_kinds` stay.

## Taken from domain hooks (roadmap)

- `PluginSettings.sample_count` goes unless a concrete consumer establishes its need, since Optimus owns the sample count.
- `single_realization` is reconsidered when agent sampling is described (slice 2); the executor's discretion over randomness does not imply one realization.
- An empty `row_kinds` is acceptable until question templates are introduced.
- Unused error serialization (`ComfyOptError.to_wire`, `details`) and duplicate UI-format wording are retired during related changes.

## Deferred

- **`COMFYUI_URL` attribution and default.** Domain hooks attributes it to `execute`. Under agent execution it reaches the MCP server's environment. The re-attribution and the carrying of `http://localhost:8188` to the code that reads it happen in the equipment slice, which is the first to need it. It does not block the observation slice. Recorded in [`notes.md`](notes.md).

## Constraints

- Validation follows the primer: `make check-fast` and only the tests an assignment names. Offline tests use no network, ComfyUI or MCP. Live criteria carry the `smoke` marker and the primer's smoke policy.
- Reuse what Optimus supplies: its interface types and fixtures. Declare nothing in a shape of our own.
- Documents that describe the retired code (`architecture.md`, `model.md`) carry a note to that effect until feature 3 rewrites them. This feature adds no prose to them.
- Registering the plugin on `clo.platforms` belongs to this feature (roadmap, feature 2), in slice 2.
- Credentials never enter a record the plugin writes (F4).

## Acceptance criteria

The story's eight criteria, with this ordering note: 1, 2 and 8 and the offline part of 7 are provable without Optimus's runtime. 3 to 6 and the live part of 7 are not.
