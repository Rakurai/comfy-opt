# Architecture

This document owns the approved engineering structure of comfy-opt and the constraints it holds. Mechanical facts (schema fields, signatures, configuration keys, module lists) belong to the code.

## Planned architecture for directed work and search

Optimus coordinates preparation, execution, measurement and publication independently. A directed client can request each through Optimus. Search uses the same domain operations after choosing a change. Objective selection, hypotheses, budgets, ranking and lessons stay with the driver. The following responsibilities guide design. No new plugin signatures, transport or file format have been agreed.

### ComfyUI capabilities

| Operation | What the editor or caller needs |
| --- | --- |
| Discover | Query the installed catalog, models, compatible ports and available tools. Distinguish missing resources from a failed discovery request. |
| Inspect | Explain the chosen version's graph, exposed controls, effective values, connections, input slots, bindings, output nodes and dependencies. Trace which paths depend on an image. |
| Create | Translate a requested effect into a connected workflow from available nodes. Return named slots, controls, outputs and outstanding requirements even when no image has been supplied. |
| Modify | Apply an exact edit directly or use the SDK editor for a requested effect. Return a candidate and the full difference from its actual base, including wiring, controls, slots and bindings. |
| Validate | Check ports, graph integrity, resources, bindings, pins and freezes. Separate a sound draft with missing inputs from readiness to execute. Report actionable objections without leaking inputs. |
| Execute | Run the approved candidate with resolved settings, correlate actual submissions, collect media and finish the execution record independently of assessment. |
| Measure | Read retained evidence and requested criteria. Return observations, checks and explicit gaps without submitting another job. |

### Design the editor's minimum useful tools first

Start with a three-image graph. Give the SDK editor the installed node descriptions, typed connections, model choices and a trace from each exposed control to the affected outputs. Test whether it can choose an available conditioning chain, identify a missing capability and ask a precise question. Compare a direct control change with an open-ended structural request. Both must produce the same kind of inspectable candidate. Clients need no knowledge of ComfyUI node encoding.

For “remove Texture”, trace the slot through its loader and encoder. Remove exclusively dependent nodes, reconnect conditioning, preserve shared nodes and reconcile controls, slot definitions and bindings together. Show removed references without deleting input files or changing older versions. Reject dangling edges, hidden changes to frozen values and edits beyond the authorized scope. Ordinary tuning cannot rewrite bindings, assessment criteria or its own permissions.

Before agreeing an Optimus interface, walk through the [four proofs](roadmap.md#four-proofs) together. Identify the smallest reusable operations and information needed for those examples, including failure reports and evidence recovery. Decide which edits need deterministic tools and which need SDK reasoning. Leave call shapes and storage choices to that review.

### Execution and publication

Preparation can return a question. Execution takes an identified candidate and independently granted authority. Optimus checks the version, scope, resolved inputs, seed policy and budget before dispatch. If a human-approved candidate changes, return it for review. The plugin finishes durable execution evidence first. Optimus must preserve it through scoring failure, drift and cleanup, even when a search cannot record a measurement. See [execution identity](model.md#planned-execution-identity-and-evidence).

For a failed baseline or interrupted submission, comfy-opt persists the available status, diagnostics, media and enqueue correlation under the assigned identity. Optimus keeps the operation and its evidence address reachable across cleanup even when no measured experiment exists. On recovery, comfy-opt checks available server evidence and reports uncertainty when no reliable match exists. Optimus reconciles that report before allowing further work.

Only Optimus writes history and publishes to Main. Initial acceptance stays explicit. For subsequent directed Main work, **Apply and run** authorizes execution and publication together. Successful execution advances the expected Main even without measurements. Exploration stays on its branch. Approved adaptation produces Integration candidates. Only explicit acceptance of a selected candidate advances Main from Integration. Check the expected Main and exact result at publication. Keep a stale or failed result inspectable without overwriting newer work. Reconnecting must never invoke the editor, render or publish a second time.

## Implementation context

The remaining sections describe the existing adapter. The planned operations extend its limited edit scope and separate execution evidence from the evaluator. The SDK work in [#135](https://github.com/Rakurai/comfy-opt/pull/135) still depends on the evaluator to write the final manifest. Its standalone retention guarantee cannot be assumed for an unrecorded optimization attempt. The pinned engine can remove that attempt after a halt. Preserve existing artifacts and check engine support before offering directed operations.

## Relationship to optimus

comfy-opt is an optimus `PlatformAdapter` for ComfyUI workflows. It subclasses optimus's base adapter class, overrides the four required execution methods (scaffold check, run, comparable-output test, evaluate) plus the failure-evidence description, and registers as platform `comfy-opt` through optimus's entry-point registry. The adapter is one top-level module of the package and the only module that imports optimus; the workflow primitives and checks it wires together live in the core layer.

Optimus owns the loop: role lifecycle, wire schemas, routing, scoring, commit envelopes, halt and abandon behavior, and agent construction. comfy-opt owns behavior behind the adapter seams: workflow import and decomposition, assembly, ComfyUI execution, comparable-output routing and visual evaluation. comfy-opt adds no lifecycle concepts that compete with optimus roles, outcomes, memory or retry semantics, and defines no prompt content, proposer check or output rewriting of its own.

Optimus's role schemas are frozen wire contracts that comfy-opt imports and never redefines. A field is a wire field only if optimus routes, scores or commits on it. Richer structure rides off-wire: evaluator result details or files under the chain-stable output directory. Optimus is a pinned git dependency (a commit SHA recorded in `pyproject.toml`), with an editable sibling checkout permitted for local work. Optimus is hosted on GitHub, so installing comfy-opt requires access to it. "Current optimus contract" means that pin.

The iteration path (`clo optimize`) targets an older optimus contract and is being replaced by a port to optimus's SDK-native loop. Until then the adapter carries two workarounds the port removes: the output checks travel as `details` constraints and as `checks.required_failed` and `checks.required_unverified` aggregate metrics because the pinned evaluation result has no constraint field. Design must not assume optimus has severity-tiered gating of proposer-check objections or an adapter-controlled commit-envelope block.

## Two entry surfaces

Two CLIs by design. `comfy-opt` holds workflow-shape commands (`import`, and `rescore`, which reads run files because optimus offers no evaluate-without-render). `rescore` scores a finished run's retained images again under the target's current goal. Chain operations (optimize, status, history, evaluate, scaffold check) belong to optimus's `clo`. optimus's own scaffold command generates a different adapter's layout and is not comfy-opt's scaffolder. Export of a winning iteration to a UI workflow is intended behavior (`docs/intent.md`) that no command provides yet.

The `comfy-opt` CLI is also a machine interface, because external drivers run it. Every command follows optimus's CLI contract: on success a bare typed result as JSON on stdout, on failure a structured error (machine-readable code, message, optional details) as JSON on stderr with a non-zero exit. Error codes are stable and additive-only, like the other consumer interfaces; `details` names the node or path where one applies. The CLI offers `--version`. `import` never prompts, so a driver can run it unattended. It needs a live ComfyUI, because converting a UI workflow reads widget names and order from the node catalog; with ComfyUI unreachable it fails and writes nothing. It accepts UI format only. `rescore` makes no ComfyUI call, so it runs with ComfyUI down, and it needs the analyst endpoint (`platform_config.role_endpoints.local`): without one there is nothing to score with, and it refuses instead of degrading as evaluation does. The semantics are under Re-scoring in `docs/model.md`.

The per-iteration output directory layout (media, the runner's output snapshot) is a documented interface for tools that read it, not an internal detail. After the first release, changes to it are additive only, and the directory carries a layout version marker so a consumer can detect a change.

## Consumer interfaces

A process that drives comfy-opt, such as a GUI or script, depends on three interfaces. Each carries a version marker and is additive-only after the first release.

**Standalone evaluation.** Optimus's `clo evaluate` runs the adapter's run and evaluate against the experiment target's current state, with no git operations and no optimization iterations. It is the way to score a starting workflow. Optimus carries no output directory or run identity into this command, so comfy-opt mints a run id for each evaluation (a consumer may supply one through the environment), refuses a reused id, and writes under its own output root, which is configurable and defaults to the target's gitignored `output/`.

**Results manifest and status file.** Each evaluation run writes a status file, replaced atomically as the run moves from running to complete or failed, and a results manifest. A consumer that restarts reads both and never relaunches the run. The manifest lists every expected output with a stable identity (run id, replica index, output node and output index), its retained file, per-axis scores, check results and the evaluator version, and carries the aggregates beside them. A missing output keeps its slot with status `missing`; a check with no evidence is `unverified`. Per-output status separates a render failure, an evaluator failure with an image, an evaluator failure without one, and a scored output. Numbers and statuses live apart from free-text evaluator prose, so a reader that must not see prose can read the numeric part alone. Seeds are resolved before submission and recorded, and variation across replicas is declared by the goal, not decided silently.

**Reference bindings.** The goal spec declares named input slots, each tied to an image-loading node, and a bindings file in the experiment target maps each slot to a reference image with an operator-supplied purpose. The consumer writes the bindings before the call. The facade uploads the references to ComfyUI, and the manifest records which reference fed which slot.

## Experiment target layout

An experiment target is a git-managed directory holding the original UI workflow (never edited), the API-format template (mutable by the proposer for both value and structural changes), per-group surface yaml files, the goal spec, the reference bindings, input media, and optimus's manifest and policy. The target carries no scripts: the plugin runner and plugin evaluator are modules of the installed adapter, so behavior does not drift between a target and the comfy-opt that runs it. The proposer edits the worktree directly; there is no separate patch artifact. Optimus's surface-compliance floor requires every file the proposer may edit to be declared as a surface entry, so the surfaces directory and the template are both declared.

Raw run output lives under a gitignored output directory that is plugin-rooted and chain-stable, outside per-iteration worktrees and outside optimus's trace directory. Commits carry insights, not logs.

A target may share its repository with a consumer's own files. Optimization runs make worktrees and commits there, and optimus commits with `git add -A`, so the target must be clean when a chain starts: every consumer file is committed or gitignored, and the iteration output directory is gitignored. The chain's first run refuses to start otherwise (`target_not_clean`, `output_not_ignored`), naming the paths and never their content. The proposer can edit only the declared surfaces, the template and the surfaces directory, so a consumer file outside them is out of its reach; a target that adds a consumer path to its manifest's surface list takes on that risk itself. `clo evaluate` performs no git operations and is unaffected.

Setup is agent-assisted by design. Import writes a setup brief for an agent or careful user, and comfy-opt performs no automatic model-family detection or default guessing.

## Execution structure

The adapter keeps the workflow primitives in a core layer that is independent of optimus and of ComfyUI transport. This is a testability boundary, not a public product surface. The adapter module is thin wiring over core.

**Adapter configuration.** The adapter declares schemas for the manifest's `platform_config` and the policy's `platform_policy`, which optimus validates when it loads the adapter; both reject unknown keys, so a misspelled block fails the load. The ComfyUI address is `platform_config.comfyui_url` when present, else the `COMFYUI_URL` environment variable, else `http://localhost:8188`; import writes none, so a target stays portable across machines. `platform_config.output_root` places the output root and is optional. The scaffold check is read-only and probes ComfyUI before anything else, so an unreachable ComfyUI yields one clear error. `platform_config.role_endpoints.local` holds the visual analyst's model endpoint: a base URL, a model name and the name of the environment variable that holds its key. A key is never written to the manifest. The block is optional everywhere; without it evaluation runs with no analyst. `platform_config.analyst_timeout_s` bounds each analyst request.

**Runner and evaluator split.** The plugin runner submits to ComfyUI, polls, collects artifacts, hashes and decode-probes outputs, and emits raw evidence with no interpretation. The runner and evaluator modules import no optimus types; the adapter wraps their results as optimus's `RunnerOutput` and `EvaluationResult`. The plugin evaluator records evidence for each output. For comparable runs it computes objective metrics, groups identical images for analyst calls when configured, derives output checks and aggregates the scores. An agent must never decide whether a run happened. The runner's structured payloads travel as JSON-encoded strings in optimus's string-valued artifact bag.

**ComfyUI facade.** One module owns all contact with the `comfyui-mcp` server and is the only code that knows its tool and action names, its pinned version and the shape of its output, so a rename or reshape upstream lands in one file. Upstream facts the facade depends on are recorded in `docs/primer-comfyui-mcp.md`. Its public interface is synchronous. Optimus calls the adapter's run and evaluate from an async executor and expects them to block, so async is quarantined inside the facade, which owns one persistent MCP session on a dedicated event-loop thread. Log capture is a string when comfy-opt launched ComfyUI itself and absent in attach mode; absent is distinct from empty and the failure evaluator must handle both.

**Chain start and iteration runs.** Optimus has no chain-start hook, so the adapter treats the first iteration-path run of its instance, which optimus makes as the baseline before any iteration, as the chain start. That run verifies the target before anything is claimed or submitted: the working tree is clean and the output directory is ignored. An unreachable ComfyUI on that run raises `comfy_unreachable`, so `clo optimize` exits non-zero before the planner is called. Optimus has already created its experiment branch and its empty start commit by then, and the original branch is untouched. On any later run an unreachable ComfyUI is recorded as a failure with phase `unreachable`, and a rejected graph as phase `submit`, so the iteration takes optimus's failure path. An iteration's run directory is the output directory optimus supplies. `docs/model.md` owns the details.

**Assembler.** A deep-merge of surface overrides into the template by node ID, then the goal's pinned inputs, run inside the runner before submission.

**Visual analyst.** The analyst is a stage of the plugin evaluator, not an optimus role. It calls an OpenAI-compatible chat endpoint, with the image inline and a JSON-schema response format, through comfy-opt's own synchronous HTTP client in a module of its own outside the core layer; core holds the analyst's view, response schema and validation, which need no transport. Its retry and failure rules are its own (ADR-0018). Its instructions ship as the system skill `visual-analyst.md` under `comfy_opt/skills/system/`, which asks for observable-media prose only: no workflow language such as nodes, samplers or parameter values. The prompt establishes that discipline; the response schema does not enforce it.

**Access to ComfyUI.** Agents never reach the MCP server. The one server process the facade launches carries two restrictions derived from the facade's operation table: `COMFYUI_MCP_TOOL_ALLOW`, the tools the facade names, and `COMFYUI_MCP_TOOL_ACTION_ALLOW`, the exact tool and action pairs. The server applies the action list only to calls that carry an action, so the tool list is what keeps tools such as `restart_comfyui` and `install_custom_node` unregistered. A preset is not used: both presets withhold tools the facade needs. A call the facade should never make is withheld by the server and surfaces as `comfy_action_withheld`, not as an unreachable ComfyUI.

## Failure handling

Failure signals from ComfyUI are recorded by phase (submit, runtime, unreachable, decode, MCP) on the runner's output, and the comparable-output test keys on their presence. A fault that stops the whole iteration routes to optimus's failure path; `docs/model.md` owns which faults are iteration-level. Optimus owns the closed set of abandon reasons and comfy-opt adds none.

An unreachable ComfyUI at chain start halts before any iteration. The visual analyst is the exception to halting on a model-call failure: a transient or malformed-answer burnout on its calls is recorded as missing evidence on the affected outputs and evaluation continues, because an evaluator stage reports what it could not judge rather than stopping the chain.

## Storage and lifecycle

- Per-iteration artifacts live under the output directory on the user's disk and never enter git.
- Optimus's own traces belong to optimus; comfy-opt neither writes there nor depends on their lifecycle.
- Chain history in git carries optimus's commit content; comfy-opt adds nothing to it.
- Export is intended to build a fresh UI workflow from the winning API state; the original layout would be a hint for surviving node IDs only, never a structural template.

## Deployment requirements

- A live ComfyUI at the configured URL; comfy-opt fails fast at run start if it is unreachable, and per-iteration unreachability routes to the failure path.
- The `comfyui-mcp` server at the version pinned by ADR-0008, reachable through the configured MCP client (Node must be available to launch it).
- A vision-capable OpenAI-compatible chat endpoint that honors a JSON-schema response format, for the shipped analyst.
- An optimus install providing the adapter protocol and registry.
- Tests fake ComfyUI behind the facade and the analyst endpoint behind its HTTP client, and never call real models in routine runs.
