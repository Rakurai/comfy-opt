# comfy-opt product requirements

This document describes the intended product. The current adapter still operates ComfyUI through a Python facade. The decisions below replace that direction for comfy-opt. Integration requires approval of amendments to Optimus R1, O4, P1 and its plugin and caller contracts, including the implications for S4 reference executions and N2 usage reporting. **Essential** requirements protect product intent. **Contract** requirements describe externally visible behavior. Proposed responsibilities and unresolved agreements are identified explicitly.

## Purpose

Optimus commissions and governs work on a revision. comfy-opt equips agents to do that work in ComfyUI. The caller can request a directed change, pursue an objective through successive experiments or render a recorded revision. The caller decides what to adopt. Optimus owns role independence, the editable surface, budgets, retries, records, rubric summaries, target conditions and termination. Comfy-opt supplies domain expertise, permissions appropriate to each responsibility, observations and evidence. It never ranks candidates or chooses a winner.

All configured models are locally owned and trusted with project content. comfy-opt adds no privacy tiers, content filtering or filesystem sandbox for model interactions. Separate role contexts protect the experiment. For example, showing the evaluator a predicted improvement could bias its judgment even when every participant is trusted.

The scope is image workflows on an operator-managed ComfyUI. Installation, process management, model downloads, training, destructive queue operations, video, parallel candidate search, exporting back to the UI and rescoring old files without rendering are outside scope. Agents may reason about compatibility without a maintained compatibility database.

## How agents work

**A1 · Essential · Agents operate ComfyUI exclusively through Artokun's MCP server.** This includes UI conversion and live discovery during building, inspection, uploads, submission, monitoring, retrieval, diagnostics and any supported interruption. Agents call the upstream tools directly. No custom MCP client, substitute tools, forwarding layer, scripted render loop or direct ComfyUI API fallback. Local artifact edits, measurements and evidence checks need no ComfyUI connection.

**Acceptance.** Trace a real experiment from node inspection through retrieval. Each ComfyUI operation comes from an authorized agent using an upstream tool. With MCP unavailable and ComfyUI reachable, the operation reports the missing capability and makes no alternate connection.

**A2 · Essential · Own as little code as possible across both projects.** Start with general role prompts, Artokun's skills and MCP server, targeted supplementary skills, permission declarations and structured requests and results. Use existing runtime facilities first. Retain custom machinery only for a specific guarantee that these facilities cannot provide. Moving a wrapper into Optimus leaves the same maintenance cost. Optimus needs no knowledge of ComfyUI node classes or input semantics.

**Acceptance.** For each custom component identify the guarantee, the existing facility considered and concrete evidence of the gap. An installed custom noise node unfamiliar to the plugin can participate in an experiment using its published interface without a code change, class registration or new input-name rule.

**A3 · Essential · Authority follows the assignment.** Optimus authorizes the revision, permitted work, limits and evidence destination. comfy-opt supplies the relevant skills, domain instructions, environment and MCP permissions. Enforce permissions outside the prompt, including actions on tools that combine inspection and mutation. An agent cannot widen its authority by choosing another tool or invocation form. A plugin declaration launches nothing. Operator policy approves the pinned server and constrains its environment. If the host cannot enforce a required grant, refuse that assignment with the missing capability identified. No agent may administer the installation. The operator starts ComfyUI.

**Acceptance.** An agent can inspect installed models while deletion through the same tool is denied before it takes effect. The builder receives the assignment and mechanical diagnostics. Its configured tools exclude history, queue inspection and output retrieval, and its work on the assignment proceeds without prior outcomes. A denied render consumes no ComfyUI job. Verify restrictions without issuing destructive operations against a real installation.

### Division of work

**A4 · Essential · Independent execution.** Optimus commissions an executor separate from the builder and evaluator. Only the executor may render. The builder receives mechanical objections and repair diagnostics without outputs or evaluation feedback. Optimus owns the agent runtime, model selection, credentials, cost controls and retries for every responsibility, including image observation. comfy-opt supplies the ComfyUI expertise. The host interface still requires agreement.

| Responsibility | Receives and does | Returns and limits |
|---|---|---|
| Proposer | Uses the objective, allowed history, rubric, workflow and live discovery to design an intervention and identify controls. | Prescription, hypothesis and neutral questions. No editing or rendering. |
| Builder | Uses the prescription or directed instruction, permitted files, node interfaces, model choices and mechanical objections to construct the workflow. | Candidate edit. No rubric, predictions, past results, rendering or grading. |
| Executor | Receives the pinned artifact, inputs, neutral instructions about what to hold fixed and vary, authorized count, limits and evidence destination. Uses MCP to conduct the experiment. | Actual submissions, job and output identities, retained files and failure facts. No candidate edits, independent retries or quality decisions. |
| Observer | Receives one image and its requested questions with measurement instructions. | Typed answers or reasons for unavailability. No search context or tool access to other images. |
| Evaluator | Uses the executed diff, permitted evidence, observations, rubric and relevant domain knowledge. | Independent interpretation, including uncertainty. No predicted effect, builder rationale, editing or adoption decision. |

**Acceptance.** A directed change starts with the caller's instruction. Only the executor can submit the resulting candidate. A standalone `clo run`, including a request for more samples, incurs executor model work even with an empty rubric. It requires no proposer, builder, evaluator, new commit or lesson. Optimus accounts for those calls and any requested observation work. A failed standalone run reports failure facts, preserves its revision and never repairs. Only change and optimization may commission a builder repair.

## What callers can discover

**H1 · Contract · Domain description.** Publish the artifact, editable surface, supplied inputs, required environment, domain settings, bounded execution controls, supported sampling and reuse, row kinds and measurement definitions through Optimus. A caller can render a request form without reading plugin code. A capability declaration cannot establish what variation is possible for a particular workflow.

**Acceptance.** Static validation reports satisfied, unsatisfied and unprobed prerequisites without model calls or side effects. A passing configuration check says nothing about service reachability. Change, Optimize and Run start with bounded agent readiness checks. Report a failed check with stage, code, guidance and usage before consuming a try, rendering or creating a commit or card.

**H9 · Contract · Live resources.** Agents discover installed nodes and models through MCP on request. Return choices and reasons for unavailable or incomplete data separately. A failed lookup must never appear as a verified empty installation.

**H12 · Contract · Progress.** Report samples and outputs as they become available with the same identities as the final result. A provisional event alone cannot prove successful execution.

## Workflow and project

**W1 · Essential · One workflow file.** The candidate is the revision's API-format `workflow.json`. A UI export is a supplied input. If placed at `workflow.json`, refuse it and explain how to supply it to the builder through `clo change`. Only an authorized edit changes the candidate. Each submitted graph must match the pinned artifact except for recorded project image substitutions and sample variation permitted by X2. A new node, rewiring or an unrequested prompt edit during execution violates the assignment.

**Acceptance.** Compare the actual submission with the pinned revision. An unexplained difference disqualifies that submission as evidence for the revision, even if its image looks correct.

**W2 · Contract · Project images.** The executing agent uploads each distinct project image to ComfyUI once per execution under a name derived from its content digest. The agent uses the returned reference only for submission and records the node, path and digest. Any other value of an `image` input is left to ComfyUI. Source: existing model.

**Acceptance.** Two nodes naming one file cause one upload. The recorded digest matches the file at the executed revision.

**W3 · Contract · Plugin settings.** Optimus owns default sample count, try, Check, repair and model-turn limits, deadlines and frozen files and directories. comfy-opt declares supported sampling limits, bounded execution controls and frozen workflow inputs as `{node_id, key}` pairs. Publish typed domain settings, bounds and defaults as JSON Schema. Reject unknown keys by name. Supply `COMFYUI_URL` to the authorized MCP server, defaulting to `http://localhost:8188`. Model endpoints and keys belong to Optimus and stay out of plugin settings.

Publish caller-settable variation controls with types and bounds. Standalone runs accept count and declared execution controls only. Directed changes also carry caller instructions and context. Report conflicts as typed data identifying the affected input and prevailing constraint.

**Acceptance.** A form renders a sample-count control with its default and bounds from Optimus's published schema alone. A configuration with an unknown key is refused naming the key. The recorded provenance holds no key.

## Check

**K1 · Essential · Local validity only.** After Optimus checks syntax and the editable surface, report all local domain objections together. Compare frozen inputs to the parent tree, require referenced project images under `input/` to be files and reject unreadable workflows or UI exports. Name the file, node, input and correction where applicable. Include a value when it helps the builder correct the problem and respects F4.

Check makes no live queries. The builder can inspect installed nodes and models through MCP. At submission, ComfyUI's rejection of a missing class or model is an `invalid_candidate` failure with mechanical detail for repair. An unavailable service is an infrastructure failure. Neither image quality nor rubric answers enter Check.

**Acceptance.** With MCP offline, a changed frozen input and missing project image yield both objections without a connection attempt. A locally valid candidate proceeds to execution even when the installed catalog is unknown.

## Execution

**X1 · Essential · Account for each render.** An authorized agent submits one graph per sample, follows the job through MCP, retrieves every `SaveImage` output and retains its identity by sample, node and output index. Probe each file for decodability. Preserve missing slots. One sample can produce several images or none.

**Acceptance.** One submission with two expected save nodes and only one returned image yields one sample, one retained image and a missing slot for the other node.

**X2 · Essential · More draws from the same workflow.** A request for repeated generation authorizes the executor to vary only sources of randomness by default. A seed is an ordinary workflow parameter. Apply the following precedence to each proposed variation.

1. Operator-frozen inputs remain fixed across edits and execution. No other instruction can unlock them.
2. Experiment controls determine what must stay fixed and what may vary. During optimization the proposer defines them within the caller's scope. For a directed change or standalone run they come from the caller's request. A change to the candidate gives no implicit permission to vary the edited parameter across samples.
3. Within those bounds, the executor uses the workflow's evident intent, published interfaces and connections to identify sources of randomness and choose which to vary. Changing a prompt, sampler, conditioning image or other non-random setting between samples requires explicit authorization.

Trace linked and shared inputs to their sources. Neither an input name nor a widget flag establishes its meaning. If variation cannot be isolated safely, preserve the setting and report the limitation. Record every variation as typed sample settings, including the affected node and input, original and submitted values and any uncontrolled randomness. No universal seed schedule or mandatory sampling sidecar. A configuration diff informs the evaluator but cannot establish comparability or guarantee identical pixels.

**Acceptance.** Hold upstream composition and restoration fixed while varying a custom downstream noise source reached through a linked integer. Only the authorized source changes. If the same source also drives the locked restoration step, report the conflict without changing it or rewiring the candidate. In a separate experiment explicitly varying composition, the permitted difference changes accordingly.

**X3 · Contract · Sample count.** Optimus supplies the requested count and starting index. Report requested and actual counts, sample identities, outputs and limitations separately. Distinguish fixed settings, unknown randomness, an unavailable control and a verified single realization. Failure to recognize a seed establishes none of these by itself. A repeated render need not be an independent draw.

**X4 · Contract · Additional samples.** Preserve earlier evidence and associate new attempts with the same revision and fresh sample identities. Carry forward the authorized controls and prior settings needed to continue a sequence where supported. Report repeats or inability to establish novelty. Never claim independent variation from a new index alone.

**Acceptance.** After samples 1–4, a request for two more produces separate records for 5 and 6 when feasible. The records show what varied, what stayed fixed and any limitation. Prior files remain unchanged.

**X5 · Essential · Rendering a revision.** `clo run --at <commit>` renders that revision's workflow without the operator's checkout changing. Optimus supplies a detached, read-only tree of the revision as the project directory and the revision's rubric in the request, and never the operator's checkout. The executing agent reads the workflow and supplied inputs from that tree and submits through MCP. ComfyUI holds no per-branch state: nothing is saved to its workflow library, so any revision reaches ComfyUI by submission and its images by upload. Source: O4; contract `project_dir`; existing runner.

**Acceptance.** With the operator on another branch with uncommitted work, a run at an older commit renders that commit's workflow and leaves the checkout untouched.

**X6 · Contract · Execution evidence.** Every attempt has its own writable evidence directory, assigned by Optimus, which the plugin never reuses or overwrites. It holds a status record (`running`, `complete` or `failed`, replaced atomically), the observation records, captured ComfyUI logs when available and each output at `outputs/sample-<s>/<node id>-<output index>/<file>`. Each output is reported with an evidence reference: a path relative to the evidence directory with forward slashes, never absolute and never escaping it, a media type and a `sha256:` digest. Each output also records its sample, node, output index, decoded flag and dimensions, each sample its available parameter values and graph digest with any gaps identified, and the execution the project images uploaded. The layout changes additively. A reader reports a failed reference check as exactly one of missing, unreadable, unsupported or mismatched. Source: G2, contract evidence references; existing run directory.

Keep generated files outside Git. Correlate revision, attempt, sample, authorized differences, submitted graph, MCP response, ComfyUI job and retained outputs. Separate what the agent requested from what the server acknowledged and what completed. A digest or agent account alone cannot establish that the candidate ran.

Carry a machine-readable verification status separately from completion and answer availability. Identify the affected samples or outputs and the evidence behind each limitation. Use `verified`, `incomplete` and `contradicted` for corroborated execution, insufficient proof and contrary evidence respectively. Retain outputs and observations with incomplete corroboration and expose the limitation to callers and the evaluator. A proven mismatch cannot substantiate a claim about the intended revision. A deterministic local check reads the host’s captured tool arguments and results against the authorized graph and retained files. It makes no MCP calls. Keep execution verification independent of a later file integrity check.

When the upstream MCP server lacks required evidence, document the gap with a reproducible issue or contribution to Artokun. Keep the limitation visible until resolved. No alternate ComfyUI access path.

**Acceptance.** A completed render with a known job and file but insufficient proof of the submitted settings retains both the image and a structured limitation. A wrong job or unauthorized graph difference contradicts attribution. A later change to a file produces an evidence digest mismatch without rewriting the execution record. Neither condition erases verified evidence from other samples. An ambiguous submission stays unresolved until corroborated.

**X7 · Essential · Bounded work.** Optimus controls model turns, renders, deadlines and retries across the entire assignment. Enforce limits before dispatch, including concurrent calls and alternate actions capable of rendering. A timeout after submission leaves a possibly live job. Prevent further unauthorized work, preserve the job identity when known and report its state. On SIGINT, stop without another model call or cancellation attempt. Only after a deadline may Optimus commission a separately authorized, turn- and time-bounded cancellation through an agent using MCP, and only for a safely identifiable job. Record the outcome separately. Include outstanding or ambiguous jobs, known identifiers and sample scope in the terminal event and error result. Preserve unresolved jobs for read-only status after restart. Never clear the queue or interrupt an unrelated job. Distinguish a plugin limit from expiration of the host deadline.

**Acceptance.** With one render remaining, two competing submissions can start at most one job. Losing its acknowledgement does not authorize a replacement. A deadline ends the assignment even if ComfyUI continues working. A late result cannot overwrite a repair's evidence.

## Observation

**B1 · Essential · Typed answers with availability.** For each question of the effective rubric the plugin answers once per subject of the question's scope: once per execution, once per sample or once per output. An answer is available, with exactly one finite value of the declared type satisfying its bounds or allowed values, or unavailable, with a reason. `false`, `0` and `""` are values. A value that is invalid, non-finite or undecodable is not recorded and its answer is unavailable. A question introduced later has no earlier answer, and never asked stays distinct from unavailable. The plugin never fills a default or estimates. Source: contract Measurement data; M1.

**Acceptance.** The conformance cases of the contract hold: two samples and three outputs with one execution question yield one answer and three output records; an undecodable image makes its answers unavailable and leaves siblings available.

**B2 · Essential · No default measurements.** The plugin takes no measurement the rubric did not request. With an empty rubric it still returns one record per output: identity, file, `sha256`, dimensions and decode status, with no answers, score or verdict. Source: M1, A1, contract conformance case "No requested measurements"; confirmed by the owner.

**Acceptance.** A directed change with four samples, one output per sample and an empty rubric shows four outputs and no number the plugin computed from the images.

**B3 · Contract · The `run` source.** Offer only verifiable facts from the execution record, including actual sample count, realized settings, output dimensions, decode status and digest. Declare each supported measurement with an ID, scope, type and label. Defer derived image metrics and execution timing until a concrete rubric needs them. Keep any fact that cannot be established unavailable with a reason.

**Acceptance.** A question about output width returns the decoded width for a readable file. A corrupt sibling has an unavailable width and can still have a known digest and a false decode status. No sharpness or luminance computation runs.

**B4 · Essential · Independent vision observation.** Optimus invokes an isolated observer through its governed runtime. comfy-opt supplies the requested questions, answer constraints and measurement instructions. Group applicable questions for one image in a single request. Exclude the goal, strategy, prediction, desired answers, other images and access to prior conversations or unrelated tools. Use the 0.00 to 1.00 guidance anchors only for float ratings explicitly bounded by those endpoints. Describe observable presence from absent through weak, partial, strong and full without revealing a target.

Optimus governs bounded retries. If observation is unavailable or the response remains invalid, preserve the image and mark affected answers unavailable with reasons. Optional commentary stays in local evidence outside Git. comfy-opt maintains no separate vision client.

**Acceptance.** A failed observer leaves `run` answers intact. A marker in the goal or prediction never reaches the observer. A boolean question and a float bounded from 1 to 5 receive no unit-interval anchors.

**B5 · Contract · Shared analysis.** Outputs of one execution with identical bytes share one analysis per question and measurement context and each keeps its own output record and answer. Each output records its content digest and measurement context. Optimus supplies an opaque identity for the effective model configuration. A changed endpoint, model or measurement instruction invalidates reuse without exposing credentials or addresses. Reuse across executions happens only when Optimus supplies the earlier answer in the request, and an answer reused carries `reused_from`. Source: contract Reuse measurements and Output record fields; N3.

**Acceptance.** Two byte-identical outputs make one observer call and produce two answered output records.

**B6 · Contract · Provenance.** Each answer records what produced it: the plugin's package name and source revision, the measurement ID for a `run` answer, the settings that apply, including the observer's model identifier and instruction text identifier, and evidence references. Never a URL, a key or free text. Source: contract Observation fields; N3.

## Failure reporting

**F1 · Essential · Facts, not decisions.** The plugin reports what happened as failure facts: a responsibility (`candidate` or `infrastructure`), a kind, a bounded message, an optional diagnostic and the failing sample, output or node when known. A graph ComfyUI rejects is `invalid_candidate`. A node that fails at runtime is `execution_error`, and an execution that ends with no image is `no_usable_output`. Missing samples with usable output remaining are `partial_output`. A plugin-declared limit that lapsed is `limit_exceeded`. An unreachable ComfyUI or MCP server is `service_unavailable`, and a refused credential `authentication_failed`. Memory exhaustion is `resource_exhausted`, classified as candidate when the workflow's own settings caused it. The plugin does not decide to retry, repair, abandon or halt, and it does not turn a failed read into an empty result. A message states the failure and never quotes a rubric question. A failure to observe an answer is an unavailable answer with a reason, not a failure fact. Source: F1, F2; contract Failure facts; existing `Failure`.

**Acceptance.** A graph ComfyUI rejects reports `invalid_candidate` with the node and ComfyUI's message, and no execution outcome beyond the facts.

**F2 · Contract · Fault scope and infrastructure.** A fault confined to one sample stays on that sample, and the others render and are observed. A fault that spoiled every sample is reported at the execution. The responsibility field carries the distinction Optimus needs to halt on infrastructure and abandon on a candidate. Usable outputs survive a partial failure. Source: F2; contract Failure facts.

**Acceptance.** One sample failing at runtime in four leaves three outputs observable and the failed slot recorded with its kind and node.

**F3 · Contract · Failure detail for repair.** The facts reach the builder as mechanical failure details: kind, node id and ComfyUI's message for the failing node, bounded in length. Keep actionable wording and relevant input values. Omit credentials and evaluation feedback. Source: R1 builder row; contract Failure facts; existing released feedback.

**F4 · Essential · Credentials stay out of records.** Keep model credentials and credentials embedded in endpoint addresses out of evidence, Git and logs. Ordinary workflow values may appear in requests, diagnostics and execution evidence. Source: G2, N2. This is hygiene within one trust domain, not a trust boundary.

**Acceptance.** A diagnostic can identify an invalid workflow value. No credential from a configured model or endpoint appears in the retained records or logs.

## Domain guidance

**D1 · Essential · Guidance advises.** Guidance supplied for any role advises. It cannot set a threshold, change a target, authorize a retry, widen the surface, impose a ranking or end a search. Each role's guidance holds only what that role may receive: the builder's guidance never mentions the rubric, scores or evaluation. Source: P1 Extend role guidance, P2; R1.

**Acceptance.** A reviewer reading the builder's guidance finds no reference to measurement or evaluation. No guidance text contains a threshold.

**D2 · Builder.** Supply API workflow conventions, a starting graph, project image handling, frozen inputs and minimal edits. Equip the builder to inspect actual node interfaces, connections and installed models. Preserve unrelated parameters.

**D3 · Proposer.** Explain interventions, model dependencies, sources of variation and neutral questions. Specify what a comparison should hold constant and what may vary without passing the prediction to execution. Optimus can restrict the fields delivered but cannot certify the neutrality of free text. Check the handoff for predictions that could bias execution.

**D4 · Evaluator.** Explain measurement limits, duplicate images, sample variation and possible confounders. Use verification status to qualify conclusions. Distinguish a failed intervention from one that ran and disappointed using the submitted configuration and evidence.

**D5 · Skills.** General prompts define each responsibility. Load relevant upstream skills and supplement only gaps in domain knowledge or project conventions. Review what each role can learn and do through skills, attached resources and tools. A text summary alone cannot substitute for live inspection.

**D6 · Execution.** Teach agents to trace controls through connections, preserve locked values, associate each submission with its outputs, recognize ambiguous completion and return mechanical diagnostics. Skills cannot authorize repairs or additional renders.

## Establishing a workflow from a UI export

**V1 · Contract · Conversion in the first change.** `clo start` creates the project and setup commit without a try. The first `clo change` can describe a workflow from scratch or supply a UI export as an optional declared file input with an editable instruction such as “Establish the workflow from this.” For an export, the builder passes the graph inline to the upstream MCP conversion action, checks diagnostics and writes the API graph to `workflow.json`. The export remains an unchanged input. No separate comfy-opt CLI, setup hook or special operation.

Equip the builder for conversion only on a first change with a supplied export. The upstream action also accepts paths. That fact alone does not block conversion or require custom tooling. A description-only change needs no conversion capability.

The ordinary Check and execution process follows. Only the executor may render. The completed change produces the first try card. For a supplied export, expose its name, in-tree path and digest on that card. Where faithful conversion cannot be established, identify the affected node and connection for correction instead of presenting a lossy graph as a successful conversion.

**Acceptance.** Start creates a `project_setup` card and no try card. A description alone can establish the workflow. With an export, the first change card identifies both the supplied input and the candidate. Compare bypass, reroute and primitive wiring with an independently exported API graph. A dropped required connection reported alongside a returned graph prevents acceptance.

## Worked experiment

An operator wants more detail in fabric while preserving composition. The proposer inspects the workflow and available nodes using upstream skills and MCP. It prescribes a conditioning edit and asks for two renders varying only the downstream detail noise. Only the proposer uses the prediction at this stage. The builder inspects the conditioning interface, edits the permitted text and returns the diff. Check examines frozen values, workflow format and project image paths. Optimus pins the accepted candidate and grants two submissions.

The executor traces a custom detail node to its integer source, checks that the source does not drive composition and uses the two authorized settings. It uploads the project image once and submits each graph through MCP. The runtime must enforce the grant and retain evidence linking both calls to jobs. The agent retrieves two images per job. Evidence checks tie four files to two samples of one revision. A missing fourth file retains its slot.

The observer answers the requested fabric question independently for each distinct image. The evaluator receives the executed differences and observations, including any missing answer, and explains whether composition stayed stable and what the small sample leaves uncertain. Optimus records the result and decides whether work continues. The caller decides what to keep.

## Acceptance scenarios

| Scenario | Exercise | Required observation |
|---|---|---|
| X-A1 · Directed edit, default samples | `clo change` on a one-output workflow with four authorized samples and an empty rubric. | Four outputs with identities and digests, a diff, no answer, summary or verdict. |
| X-A2 · Quick preview | The same request with a count of one. | One output. Nothing else differs. |
| X-A3 · Seeds across edits | A prompt-only change, then a change asking for a different seed. | With all other settings locked, only the requested inputs change. Actual values are traceable per sample. |
| X-A4 · Revision from another checkout | `clo run --at <older commit> --count 2` while the operator holds another branch with uncommitted work. | That commit's workflow renders, and no ref, commit or working file changes. |
| X-A5 · More samples | Two more samples at a revision that already has four. | A distinct batch, variation or limitations recorded, original evidence untouched. |
| X-A6 · Partial failure | One of four samples fails at runtime. | Three usable outputs, the failed slot with phase and node, answers for the three. |
| X-A7 · Missing evidence | A rubric with a `vlm` question, a `run` question and a later-added question, with the observer unreachable. | The `run` answers present, the `vlm` answers unavailable with reasons, the later question absent from earlier tries. |
| X-A8 · Zero is a value | A float `run` question that answers `0.0`, a boolean answering `false` and a text answering `""`. | Three available answers with their types. |
| X-A9 · Invalid candidate | Try a frozen edit, a locally valid graph rejected for a missing model and a render with poor image quality separately. | Only the frozen edit fails Check. Submission reports the missing model as `invalid_candidate`. Quality stays with the evaluator. |
| X-A10 · Infrastructure | ComfyUI is stopped. | An infrastructure fact, no invented output, no candidate fault. |
| X-A11 · Identical images | Two samples produce the same bytes. | Two output records, one observer call. |
| X-A12 · Conversion | Supply the first change with a UI export containing a bypassed node, a reroute and an unresolved connection. | The unresolved connection prevents acceptance. With the connection repaired, the converted graph preserves the intended wiring. |
| X-A13 · Default variation | Request `clo run --count 4` on a workflow with multiple randomness sources and no variation instructions. | Only eligible randomness changes. Prompt, sampler and image stay fixed. Every difference is recorded. |
| X-A14 · Precedence | A caller asks to vary a frozen seed and locks a second source during a directed change. | Both stay fixed. The conflict is reported. Only other eligible randomness remains at the executor’s discretion. |

## Agreements still needed

These are design dependencies for discussion. No change to the Optimus contract is assumed.

| Question | What would settle it |
|---|---|
| How does Optimus commission execution and observation? | Reconcile R1 and O4 with an independent executor and model-backed standalone runs. Agree on independent role contexts, capability failures, cost reporting and the measurement context shared for reuse. Measure execution cost in E1. |
| How are agents equipped? | Demonstrate role-specific skill loading, instructions, environment and direct upstream MCP access in the host runtime. Verify upstream licensing and provenance. Preserve domain description, configuration schemas, resource discovery and unavailable reasons for callers. |
| Can the runtime enforce authority? | Demonstrate action-level denial, parallel budget enforcement, deadline behavior and safe job cancellation where supported. Measure turns, latency and cost per experiment. A permission list by tool name alone cannot separate mixed actions. |
| What proves execution? | The pinned MCP history summary omits submitted inputs. Test runtime call records, MCP responses and retrieved metadata against known submissions, including failures. Resolve any upstream gap without bypassing MCP. Agree how provisional progress reconciles with final records. |
| How are experiment controls exchanged? | Agree how caller controls and the proposer’s neutral instructions reach execution, how to continue earlier draws and how callers display actual samples separately from image counts. |
| How do callers present verification? | Confirm caller field placement, per-source counts, sample-level exclusions and the proposed treatment of incomplete evidence for targets and selection. Preserve missing slots and execution failures in durable change and try records. |
| How does Optimus assess role independence? | Reconcile R1’s current test of what a role could retrieve with a test of the context actually delivered and used during conversion, execution and repair. Explicitly review that change with Optimus. |
| Which local facilities are necessary? | Verify host and upstream facilities before retaining local evidence parsing or storage code. Preserve typed answers, independence and integrity. |
