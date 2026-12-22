# Roadmap

As of 22 December 2026. The [product requirements](PRD.md) describe where comfy-opt is going: the Optimus domain plugin that equips agents to work in ComfyUI. The code on `main` still implements the earlier adapter, in which the plugin drove ComfyUI itself through a Python facade, and the documents that describe the code say so. The route below replaces the earlier plan for a plugin-driven port, which the agent-driven design supersedes.

## Route

The direction is that Optimus commissions independent agents (builder, executor, observer) and comfy-opt equips them with ComfyUI skills, instructions, permitted MCP actions and deterministic checks. Agents operate ComfyUI only through Artokun's MCP server (A1). Optimus's amendments to its roles, plugin contract and caller contract land before comfy-opt is used, so they do not gate the planning below. They gate what can be tested end to end.

The change is one coordinated replacement with no dual support. The current adapter stays on `main`, unchanged, as the baseline arm of Optimus's first live comparison of its independent roles (E1) until the replacement merges. No earlier record, layout or adapter format is read afterward.

Work divides into three features and one spike, with a joint feasibility check as an explicit dependency:

| Order | Work | Outcome | Starts |
|---|---|---|---|
| 1 | Domain hooks (feature, [story](stories/domain-hooks/story.md)) | The deterministic parts of the plugin work against Optimus's interface types and fixtures: description and settings schema, Check, `run` measurements over retained evidence, and reading evidence references. | Now |
| 1 | Source spike: what the pinned server proves | A read-only reading of the pinned MCP server and its restriction environment answers whether a submission can be proved from tool arguments and responses, and whether per-action grants can be expressed. | Now, alongside the feature |
| 2 | Equip the agents (feature, tentative) | Skills, permission declarations and instructions for the executor, builder and proposer, plus the local check that reads the host's captured calls and reports `verified`, `incomplete` or `contradicted`. | When Optimus agrees the agent-execution contract, the source spike returns and the joint feasibility check reports |
| 3 | Replace the adapter (feature, tentative) | The facade, runner, evaluator, goal and output-check modules, derived seeds, dedicated import CLI, Python conversion code and scaffold probe are removed (the builder converts exports through MCP in the first change, with no replacement command or setup hook); architecture, model, operator proof, README, standards and skills guidance describe the new code. | After 2 |

Domain hooks and the spike are independent and start together. Domain hooks first because it is useful under every outcome of the spike: Check, `run` measurements and evidence reading do not depend on how the executor is equipped. The source spike goes alongside because its answer shapes feature 2 and the verification check, which is the part of the design with the least evidence behind it. The source spike establishes only what Artokun's server exposes. It cannot show how the agent runtime handles permissions, concurrent submissions, execution evidence or tool-call failures, so it does not replace the joint feasibility check.

The Optimus pin on `main` moves only when a merged feature needs a change on Optimus's `main`. Each feature's branch moves it to the commit it needs. The existing `plugin-cutover` feature is retired (below); its pin move goes with it.

### What the retired `plugin-cutover` feature leaves

The earlier feature planned a plugin that rendered through the facade. Three slices merged to its feature branch (never to `main`) and a fourth had only a design and red tests. The branch remains as a source to port from; nothing on it is merged.

- **Carried into domain hooks:** the plugin's Check, the `run`-source measurement answers with availability and provenance, the evidence layout and reference reading, and the settings schema.
- **Dropped:** the plugin's render loop, derived seeds and sampling, failure classification from the plugin's own runs, plugin-side cancel and serialized submission, and the observer client. The design makes the executor agent responsible for rendering, Optimus for limits and the observer, and the host for cancellation after a deadline.
- **Kept as input to feature 2:** slice 4's reading of the pinned server's `queue` tool. It offers `cancel` and `cancel_queued`, and `cancel` interrupts whatever runs when no job is named, so the executor's grant must require a job identity. The primer records it.

## Waiting on a finding

- **Role guidance content.** What the proposer, builder and evaluator are told beyond the minimum (D2 to D4), and which of the role-guidance draft at `52f04ce:docs/agent-design.md` survives, wait for E1. The draft is input: only content that advises survives, and vocabularies Optimus's independent roles now own do not. Feature 2 ships the guidance the executor and builder need to work at all.
- **Product limits.** Optimus sets try, repair, model-turn and render limits from E1's measured cost and latency. comfy-opt declares only its own execution controls.
- **Whether the runtime can enforce the design.** Action-level denial, parallel budget enforcement and proof from the host's call record are Optimus's and the joint feasibility check's to demonstrate (see [the directive](optimus-directive.md)). If enforcement fails, the design refuses the operations that need it. Feature 2 depends on that check and does not start without its report; reopen its scope when the check reports.

## Open decisions

- **Loading.** Optimus's interface today requires `execute`. Domain hooks adds no placeholder `execute`, compatibility shim or temporary execution mechanism to satisfy it. Plugin loading and integration wait for the agreed agent-execution contract.
- **Upstream gaps.** Gaps in Artokun's server that the spike finds are recorded here and in the primer. Nothing is filed upstream without a new decision.
- The PRD's table of agreements still needed with Optimus stays open until a feature planner needs one.

## Settled

- **The importer is retired** as part of replacing the adapter. It, its conversion code and the scaffold probe stay in the baseline until then.
- **No plugin-side concurrency or cancellation standards.** Those concerns moved to Optimus's runtime. The domain requirement stays: cancellation targets an identified job and never interrupts unrelated work.

## Not planned

Reopen one when an operator's failure or need names it.

- **Further graph checks.** Unsupported graph constructs on a real import, video when a suitable workflow exists, and more checks as failures warrant.
- **Calibration of observer answers.** Score anchors and performance tuning, after E1 shows what the observer's answers are worth.
- **Incremental progress events.** H12 waits until the agent interface shows what the executor can report as it works.
