# Architecture

This document owns the approved engineering structure of comfy-opt and the constraints it holds. Mechanical facts (schema fields, signatures, configuration keys, module lists) belong to the code once it exists; until then only the consequential boundaries below are approved.

## Relationship to optimus

comfy-opt is an optimus `PlatformAdapter` for ComfyUI workflows. It subclasses optimus's base adapter class, overrides the four required execution methods (scaffold check, run, comparable-output test, evaluate) and every advisory hook it cares about, and registers as platform `comfy-opt` through optimus's entry-point registry. The adapter is one top-level module of the package and the only module that imports optimus; the workflow primitives and checks it wires together live in the core layer.

Optimus owns the loop: role lifecycle, wire schemas, routing, scoring, commit envelopes, halt and abandon behavior, and agent construction. comfy-opt owns behavior behind the adapter seams: workflow import and decomposition, assembly, ComfyUI execution, comparable-output routing, visual evaluation, prompt addenda and context content, trust partitioning, output redaction, and ComfyUI-specific proposer checks. comfy-opt does not add lifecycle concepts that compete with optimus roles, outcomes, memory or retry semantics.

Optimus's role schemas are frozen wire contracts that comfy-opt imports and never redefines. A field is a wire field only if optimus routes, scores or commits on it. Richer structure rides off-wire: prompt vocabulary, evaluator result details, or files under the chain-stable output directory. Optimus is a pinned git dependency (a commit SHA recorded in `pyproject.toml`), with an editable sibling checkout permitted for local work. Optimus is hosted on the enterprise host, so installing comfy-opt requires access to it. "Current optimus contract" means that pin.

Optimus has no severity-tiered gating for proposer-check objections, no carrier for a trust flag, and no adapter-controlled commit-envelope block that comfy-opt uses. Design must not assume any of these.

## Two entry surfaces

Two CLIs by design. `comfy-opt` holds only workflow-shape commands: import, decompose, export and rendering of a composed role prompt. Chain operations (optimize, status, history, evaluate, scaffold check) belong to optimus's `clo`. optimus's own scaffold command generates a different adapter's layout and is not comfy-opt's scaffolder.

The `comfy-opt` CLI is also a machine interface, because external drivers run it. Every command follows optimus's CLI contract: on success a bare typed result as JSON on stdout, on failure a structured error (machine-readable code, message, optional details) as JSON on stderr with a non-zero exit. Error codes are stable and additive-only, like the other consumer interfaces; `details` names the node or path where one applies. The CLI offers `--version`. `import` never prompts, so a driver can run it unattended. It needs a live ComfyUI, because converting a UI workflow reads widget names and order from the node catalog; with ComfyUI unreachable it fails and writes nothing. It accepts UI format only. `export` selects the best successful iteration by default and accepts an explicit iteration to override the winner.

The per-iteration output directory layout (media, the runner's output snapshot, the audit log) is a documented interface for tools that read it, not an internal detail. After the first release, changes to it are additive only, and the directory carries a layout version marker so a consumer can detect a change.

## Consumer interfaces

A process that drives comfy-opt, such as a GUI or script, depends on three interfaces. Each carries a version marker and is additive-only after the first release.

**Standalone evaluation.** Optimus's `clo evaluate` runs the adapter's run and evaluate against the experiment target's current state, with no git operations and no optimization iterations. It is the way to score a starting workflow. Optimus carries no output directory or run identity into this command, so comfy-opt mints a run id for each evaluation (a consumer may supply one through the environment), refuses a reused id, and writes under its own output root, which is configurable and defaults to the target's gitignored `output/`.

**Results manifest and status file.** Each evaluation run writes a status file, replaced atomically as the run moves from running to complete or failed, and a results manifest. A consumer that restarts reads both and never relaunches the run. The manifest lists every expected output with a stable identity (run id, replica index, output node and output index), its retained file, per-axis scores, check results and the evaluator version, and carries the aggregates beside them. A missing output keeps its slot with status `missing`; a check with no evidence is `unverified`. Per-output status separates a render failure, an evaluator failure with an image, an evaluator failure without one, and a scored output. Numbers and statuses live apart from free-text evaluator prose, so a reader that must not see prose can read the numeric part alone. Seeds are resolved before submission and recorded, and variation across replicas is declared by the goal, not decided silently.

**Reference bindings.** The goal spec declares named input slots, each tied to an image-loading node, and a bindings file in the experiment target maps each slot to a reference image with an operator-supplied purpose. The consumer writes the bindings before the call. The facade uploads the references to ComfyUI, and the manifest records which reference fed which slot.

## Experiment target layout

An experiment target is a git-managed directory holding the original UI workflow (never edited), the API-format template (mutable by the proposer for both value and structural changes), per-group surface yaml files, the goal spec and its trusted sidecar, input media, and optimus's manifest and policy. The target carries no scripts: the plugin runner and plugin evaluator are modules of the installed adapter, so behavior does not drift between a target and the comfy-opt that runs it. The proposer edits the worktree directly; there is no separate patch artifact and the proposer check inspects the diff against the parent. Optimus's surface-compliance floor requires every file the proposer may edit to be declared as a surface entry, so the surfaces directory and the template are both declared.

Raw run output, audit logs and debug captures live under a gitignored output directory that is plugin-rooted and chain-stable, outside per-iteration worktrees and outside optimus's trace directory. The trusted sidecar and the output directory are gitignored by default because they may hold resolved trusted content. Commits carry insights, not logs: only the post-transform agent-evaluator output and the numeric metrics it summarized reach chain history.

A target may share its repository with a consumer's own files. Optimization runs make worktrees and commits there, and optimus commits with `git add -A`, so the target must be clean when a chain starts: every consumer file is committed or gitignored, and the iteration output directory is gitignored. The chain's first run refuses to start otherwise (`target_not_clean`, `output_not_ignored`), naming the paths and never their content. The proposer can edit only the declared surfaces, the template and the surfaces directory, so a consumer file outside them is out of its reach; a target that adds a consumer path to its manifest's surface list takes on that risk itself. `clo evaluate` performs no git operations and is unaffected.

Setup is agent-assisted by design. Import writes a setup brief for an agent or careful user, and comfy-opt performs no automatic model-family detection or default guessing.

## Execution structure

The adapter keeps the workflow primitives in a core layer that is independent of optimus and of ComfyUI transport. This is a testability boundary, not a public product surface. The adapter module is thin wiring over core.

**Adapter configuration.** The adapter declares schemas for the manifest's `platform_config` and the policy's `platform_policy`, which optimus validates when it loads the adapter; both reject unknown keys, so a misspelled block fails the load. The ComfyUI address is `platform_config.comfyui_url` when present, else the `COMFYUI_URL` environment variable, else `http://localhost:8188`; import writes none, so a target stays portable across machines. `platform_config.output_root` places the output root and is optional. The scaffold check is read-only and probes ComfyUI before anything else, so an unreachable ComfyUI yields one clear error. `platform_config.role_endpoints` holds the model endpoints of the endpoint-tier split: one entry per tier, `frontier` and `local`, each with a base URL, a model name and the name of the environment variable that holds its key. A key is never written to the manifest. The block is optional for the scaffold check and `clo evaluate`, which call no model, and required by `clo optimize`.

**Runner and evaluator split.** The plugin runner submits to ComfyUI, polls, collects artifacts, hashes and decode-probes outputs, and emits raw evidence with no interpretation. The runner and evaluator modules import no optimus types; the adapter wraps their results as optimus's `RunnerOutput` and `EvaluationResult`. The plugin evaluator runs only when the router finds comparable output: frame sampling, objective metrics, the visual analyst, cross-segment analysis and aggregation. An agent must never decide whether a run happened. The runner's structured payloads travel as JSON-encoded strings in optimus's string-valued artifact bag.

**ComfyUI facade.** One module owns all contact with the `comfyui-mcp` server and is the only code that knows its tool and action names, its pinned version and the shape of its output, so a rename or reshape upstream lands in one file. Upstream facts the facade depends on are recorded in `docs/primer-comfyui-mcp.md`. Its public interface is synchronous. Optimus calls the adapter's run and evaluate from an async executor and expects them to block, so async is quarantined inside the facade, which owns one persistent MCP session on a dedicated event-loop thread. Log capture is a string when comfy-opt launched ComfyUI itself and absent in attach mode; absent is distinct from empty and the failure evaluator must handle both.

**Chain start and iteration runs.** Optimus has no chain-start hook, so the adapter treats the first iteration-path run of its instance, which optimus makes as the baseline before any iteration, as the chain start. That run verifies the configuration and the target before anything is claimed or submitted: the role endpoints are configured and their key variables are set, the working tree is clean and the output directory is ignored. An unreachable ComfyUI on that run raises `comfy_unreachable`, so `clo optimize` exits non-zero before the planner is called. Optimus has already created its experiment branch and its empty start commit by then, and the original branch is untouched. On any later run an unreachable ComfyUI is recorded as a failure with phase `unreachable`, and a rejected graph as phase `submit`, so the iteration takes optimus's failure path. An iteration's run directory is the output directory optimus supplies; the sidecar it needs lives in the chain's own checkout, because a worktree holds only tracked files. Model.md owns the details.

**Assembler.** A trivial deep-merge of surface overrides into the template by node ID, run inside the runner before submission. It also performs trusted-reference substitution, which makes it the only point where trusted values enter the data flow toward ComfyUI.

**Role content.** Prompts for the four primary roles, the visual analyst, the proposer critic and the output transform compose through one layered skill mechanism: system defaults, optional global, workflow, and experiment layers. The composition runs once at chain start and does not hot-reload. System bracketing text on primary roles cannot be excluded. Role and prompt content live in a separate package area from system code so users can tune behavior without touching the adapter; their rules are owned elsewhere.

**Per-role call wrapper.** A comfy-opt role runner wraps optimus's call machinery to select each role's endpoint by role identity, write the audit record per call, and apply opt-in debug capture. It lives in the adapter module, reads `platform_config.role_endpoints` from the iteration context's manifest, and passes optimus's per-call `Endpoint` value with the tier's model name, so the environment variables that select one endpoint per process are never relied on. A role with no tier is refused rather than defaulted. Each call appends one line to `trust_audit.jsonl` in the iteration's output directory, naming the role, endpoint, tier and outcome and holding no prompt, answer or key. Adapter-internal model calls (the analyst, the critic, the transform) go through optimus's typed-call primitive under the same endpoint, audit and capture helper. Optimus keeps schema retry, transient classification and halt and abandon mapping; the wrapper does not reimplement them.

**Execution shapes.** Reasoning roles are single calls; the proposer is a single call with read tools; the visual analyst is a staged media pipeline. More elaborate shapes (staged sub-calls, panels) are not pre-built: each is built only when a documented trigger fires, such as repeated proposer-check burnout on structural changes or video length that makes a single analyst call impractical. A panel review is reserved for rare high-stakes decisions because it yields consensus without differing evidence.

**Role access.** Agents never reach the MCP server. Two mechanisms hold. First, the facade declares each operation's tool, action and effect, and a registry lists the skills agents may use, each naming the facade operations it wraps; a test enumerates the registry against the facade so no skill wraps an operation that queues, writes, installs, restarts or deletes. The registry is empty until the role prompts add read capabilities. Second, the one server process the facade launches carries two restrictions derived from the same operation table: `COMFYUI_MCP_TOOL_ALLOW`, the tools the facade names, and `COMFYUI_MCP_TOOL_ACTION_ALLOW`, the exact tool and action pairs. The server applies the action list only to calls that carry an action, so the tool list is what keeps tools such as `restart_comfyui` and `install_custom_node` unregistered. A preset is not used: both presets withhold tools the facade needs. A call the facade should never make is withheld by the server and surfaces as `comfy_action_withheld`, not as an unreachable ComfyUI.

**Read tools.** Agents receive a per-role read-only set of MCP capabilities plus comfy-opt-native readers for the workflow layout, the goal, and prior iteration artifacts. Access is restricted by action, not by tool name, because upstream tools mix read and write actions (see ADR-0008). Workflow-mutating capabilities are never exposed to any agent. The native workflow inspector is distinct from ComfyUI's own workflow analysis: it maps template nodes to surface files, which ComfyUI cannot.

## Failure classification

Two classes drive two mechanisms.

- **Transient failure** (endpoint unreachable, transport timeout, auth misconfigured, out-of-memory at an endpoint) means the environment is broken. Bounded retry with backoff at the call site; on exhaustion the chain halts with no commit and a non-zero exit.
- **Output-shape failure** (schema rejected, validator rejected, check rejected) means the model is confused. Retry with feedback inside the role's loop; on exhaustion the iteration is abandoned with a marker commit and a named reason.

Optimus owns the closed set of abandon reasons and comfy-opt adds none. Every abandon counts toward the chain's abandoned-iteration limit. Two things that look like abandons are not: planner schema exhaustion halts the chain, and output-transform failure halts it, because the transform is not a role and emitting unscrubbed prose would leak trusted content. Mechanical precheck findings are a kind of check rejection and so are output-shape failures, not a third class. The proposer critic is the one documented exception to transient-burnout-halts: because it is advisory, a transient failure surfaces as prose feedback and the iteration proceeds with mechanical findings only.

Failure signals from ComfyUI are recorded by phase (submit, runtime, unreachable, decode, MCP) on the runner's output, and the comparable-output test keys on their presence. The mapping of each ComfyUI-specific failure to a class is owned by the failure-mapping ADR.

## Trust topology

Trust is structural content-flow discipline. It is not a propagated flag, a per-endpoint declaration or a runtime wire check.

Confidential values live in a gitignored sidecar. Frontier-tier roles (the planner and proposer) receive only references: handles in surfaces and prompts, and axis labels standing in for hidden descriptions. Because they never receive trusted content, nothing needs policing, and composing around a reference (moving it, dropping it, editing surrounding text) is ordinary authoring. Local-tier roles (success and failure evaluators, the visual analyst, the proposer critic, the output transform) run on endpoints the user designates as safe for confidential content and may read resolved values. The designated local tier need not be on the user's machine; it is whatever endpoint the user trusts.

The assignment of roles to tiers is static and keyed by role identity. Frontier roles run on the best reasoning endpoint available; local roles run on whatever the user designates. Bundling roles onto shared models is permitted only within a tier, never across the boundary.

The proposer critic is local-tier because its graph-shape check must parse the assembled workflow with handles substituted to real values; a workflow with unresolved handles is not parseable. Local placement lets it read that workflow without a dummy-substitution path or a second scrubber, and adversarial value is preserved through a distinct prompt persona and a different local model where available.

Three mechanisms carry the guarantee: a partition of the goal into a non-trusted half and a trusted half (only the non-trusted half reaches frontier roles); assembler substitution at submission; and the output transform, which redacts anything trusted that evaluators echoed before their output crosses to frontier roles or durable history. A generated skill mounted by role identity tells local-tier consumers what to redact and what references resolve to; it is never mounted on a frontier role. The trusted partition and that skill are read once at chain start, and the log records the partition's hash rather than its contents. Trust is opt-in by the sidecar's existence and granular by the user's choices.

An always-on audit log records, per model call, the role, endpoint, tier, whether output was scrubbed, retries and outcome, and never content. Opt-in debug capture is the only content sink; its files are always treated as trusted and never read back by any role.

Accepted costs: the planner reasons about trusted axes structurally, citing score movement but not what an axis means. Axis labels are themselves a confidentiality choice. Local-tier roles may be weaker than frontier models, so scaffolding density (score anchors, classification vocabularies, schema-enforced merges) is heavier on those roles than on the planner. A setup-time calibration of the analyst endpoint against known-good and known-bad references is a candidate warning, not a halt.

## Storage and lifecycle

- Per-iteration artifacts and traces live under the output directory on the user's disk and never enter git.
- Optimus's own traces belong to optimus; comfy-opt neither writes there nor depends on their lifecycle.
- Chain history in git carries only post-transform agent output and numeric metrics.
- Adapter context content is computed fresh on every executor invocation from the chain-level context, the plugin directory and git history. There are no persistent provider instances or per-chain caches. Memory is planner-internal state: the planner ingests the previous iteration's terminal and chain history at iteration start, with no separate memory step.
- Repair-context injection is optimus-side and comfy-opt does not reconstruct it.
- Export builds a fresh UI workflow from the winning API state. The original layout is a hint for surviving node IDs only, never a structural template.

## Deployment requirements

- A live ComfyUI at the configured URL; comfy-opt fails fast at run start if it is unreachable, and per-iteration unreachability routes to the failure path.
- The `comfyui-mcp` server at the version pinned by ADR-0008, reachable through the configured MCP client (Node must be available to launch it), with vendored skill markdown used under its license.
- A vision-capable endpoint for the shipped analyst.
- An optimus install providing the adapter protocol, the four LLM roles, the result router, the diff-time hooks, typed errors, the typed-call primitive and the adapter registry.
- Tests mock at the optimus LLM-client boundary and never call real models in routine runs.
