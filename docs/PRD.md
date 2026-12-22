# comfy-opt product requirements

comfy-opt is the Optimus domain plugin for ComfyUI image workflows. It supplies the ComfyUI expertise for the loop Optimus governs: what a workflow change can be, whether a candidate is valid, how to render it and what can be observed about the images. An operator can change a workflow in words, search for a better one under a goal, or render a revision and look at its outputs. comfy-opt executes, measures and advises. Optimus governs the process and records it. The caller commissions the work and decides what to adopt. Nothing in comfy-opt ranks candidates, recommends one or decides when to stop.

This document is the authority for comfy-opt's intended behavior and contracts. It is a target-state document: it describes where the product is going, and the code does not yet behave this way. The [Optimus product requirements](https://github.com/Rakurai/optimus/blob/main/docs/PRD.md), [caller contract](https://github.com/Rakurai/optimus/blob/main/docs/caller-contract.md) and [plugin contract](https://github.com/Rakurai/optimus/blob/main/docs/plugin-contract.md) outrank it, and a conflict is a defect here. [Architecture](architecture.md) describes how the code is built and [model](model.md) the semantics of its computations; both describe the implementation until the cutover brings it to this document. The [glossary](../CONTEXT.md) owns the terms. **Essential** requirements protect the product's purpose or the integrity of its results, and a cleanup or simplification may not remove one. **Contract** requirements are agreements another party depends on: Optimus, a plugin author, a reader of local evidence or an operator running the CLI. A contract changes by agreement with its consumers. Each requirement names its source: an unprefixed ID such as O4, R1 or C4 is an Optimus PRD requirement, "contract" names a row of the plugin contract, and "existing" names behavior this repository has today and still wants. A requirement qualified by an open question is tested provisionally at the recommended behavior.

Earlier adapter, record and layout formats carry no compatibility obligation. Moving to the redesigned Optimus is one coordinated cutover with no period of dual support. These replace existing behavior:

- A rubric of typed questions replaces `goal.yaml`, the weighted blend, the primary metric and output checks.
- Optimus's declared summaries and target conditions replace comfy-opt's aggregation, instability reading and eligibility signals.
- `clo run` replaces `clo evaluate`, and `clo change` and `clo optimize` replace `clo optimize --instruction`.

## Users and jobs

| User | Job | Evidence of success |
|---|---|---|
| Optimus as host | Obtain domain description, guidance, validation, execution and typed observations through the plugin contract | Every required capability works against a real ComfyUI without domain rules in Optimus |
| Operator | Change a workflow, render a revision, look at its images and keep or discard the change | Can trace each image to its revision, seeds and workflow, and tell an unanswered question from a negative answer |
| Plugin author | Learn from comfy-opt what a second domain must supply | Can find the domain's hooks, schemas and guidance in one place and none of them in Optimus |
| Caller author | Render a form for a request and show results | Reads comfy-opt's declarations from published schemas and its results from Optimus's records and the local evidence layout |

## Scope and non-goals

comfy-opt supports image workflows in ComfyUI API format against a ComfyUI the operator starts. Optimus runs in one trust domain, so comfy-opt has no confidential-value substitution, redaction layer, endpoint tiering or sidecar of private content. It still never writes credentials to a file, to Git or to a log.

Out of scope:

- Ranking, scoring, blending, aggregation, eligibility or any notion of a best try. Summaries are declared in the rubric and computed by Optimus.
- Stopping, repairing, abandoning or halting. comfy-opt reports facts and Optimus decides.
- Target conditions. Optimus evaluates them and the evaluator interprets qualitative ones.
- Population search, parallel candidates, video, exporting a result back to a UI workflow, and model-compatibility solving.
- Managing ComfyUI: starting, restarting, installing nodes or models, downloading, training and anything that changes the machine. The operator owns the ComfyUI process.
- Scoring previously saved outputs without rendering them again.
- Knowledge of who the caller is.

## Vocabulary

Optimus's terms are used as it defines them. The terms comfy-opt adds, such as workflow, sample, output, project image, frozen input, seed input, dedupe group and observer, are defined in the glossary. The observer is a measurement instrument behind `vlm` questions, not an Optimus role. The retired design's terms (goal, goal axis, output check, results manifest, seed replica, batch, comparable output, analyst skipped, evaluator identity, feedback and plugin evaluator) are not used.

## Plugin hooks

Each row is a capability of the plugin contract and what comfy-opt does for it. Hook names, signatures and call order are the plugin contract's. All hooks are synchronous and run on worker threads under Optimus's deadline. The table is a **Contract** with Optimus: comfy-opt implements every required row and the optional rows marked supported.

| ID | Contract capability | Level | comfy-opt behavior | Source |
|---|---|---|---|---|
| H0 | Project setup | Not a plugin hook | The plugin contract has no hook for it and Optimus leaves the project-setup commands open. Until it is settled the plugin keeps its scaffold probe and a starting manifest that needs no ComfyUI contact. | O1; existing `bootstrap` |
| H1 | Describe the domain | Required | `describe`: declares the workflow as the artifact and surface, the project images as a directory input, `COMFYUI_URL` and the analyst key as environment with the hooks that receive them and the key marked secret, domain configuration, execution controls with bounds, sampling as `seeded` or `single_realization`, reuse, the row kinds and the measurements it can answer (B3). | P1; W3 |
| H2 | Advise the proposer | Required | `guidance` for the proposer: D3. | P1; D3 |
| H3 | Support the builder | Required | `guidance` for the builder: D2. | P1; D2, K1 |
| H4 | Validate the candidate | Required | `check`: objections for domain validity (K1). Never objects to quality. | P1; K1 |
| H5 | Execute | Required | `execute`: renders the workflow (X1) and reports sample and output identities and failure facts (F1). | P1; X1 |
| H6 | Observe | Required | `observe`: answers the `run` questions (B1) for each output, sample or execution. An empty rubric still reaches the hook. | P1; B1 |
| H7 | Advise the evaluator | Required | `guidance` for the evaluator: D4. | P1; D4 |
| H8 | Retain local evidence | Required | Writes the evidence of X6 under the attempt's evidence directory and reports a reference for each output. | P1; X6 |
| H9 | Discover resources | Optional, supported | `discover`: reports the node catalog and installed model files from a live ComfyUI as choices, with the unavailable ones and their reasons. Conversion of a UI workflow stays the plugin's own command (V1), which the contract leaves outside the interface. Whether the choices enter the published schema is open (Q4). | P1; existing import |
| H10 | Extend role guidance | Optional, open | `extend_guidance`: reversal strategies, failure patterns and sample-variation advice beyond the base guidance (D3, D4). Waits for the first comparison of real guidance (Q3). | P1 |
| H11 | Control sampling | Optional, supported | Accepts a first sample index and a count, reports realized seeds and reports `single_realization` when no seed input exists (X3, X4). | P1; C4 |
| H12 | Report incremental results | Optional, not claimed | `execute_incrementally`: sample and output progress while an execution runs. Open (Q6). | C3 |
| H13 | Analyze an image | Optional, supported | `analyze`: the observer of B4, once per output that has `vlm` questions, after `observe`. | P1 |
| H14 | Reuse measurements | Optional, supported | Shares one analysis among identical images (B5), using `content_digest`, `measurement_context` and the earlier answers a request carries. | P1 |
| H15 | Cancel | Optional, supported | `cancel`: interrupts the ComfyUI job of an abandoned execution, best effort, and tolerates a later call starting while the interrupt is still taking effect (X7). Needs a queue-interrupt action in the facade's allowlist. | F3 |

## Workflow and project

**W1 · Essential · One workflow file.** The project's artifact is `workflow.json`. What the file holds is what runs. The plugin submits it as written apart from seed inputs in samples after the first (X2) and the upload names of project images (W2). A UI workflow in its place is refused with a message naming `comfy-opt import`. The builder may create and edit the file. Source: existing architecture and model; O2 surface rules.

**Acceptance.** An edit to a prompt changes only that prompt in the submitted graph. A `workflow.json` in UI format is refused before any render.

**W2 · Contract · Project images.** A project image is uploaded to ComfyUI once per execution under a name derived from its content digest, the loader node is pointed at the uploaded name for the submission only, and the node, path and digest are recorded. Any other value of an `image` input is left to ComfyUI. Source: existing model.

**Acceptance.** Two nodes naming one file cause one upload. The recorded digest matches the file at the executed revision.

**W3 · Contract · Plugin settings.** Each setting has one owner. Optimus owns the default sample count, the try, Check, repair and model-turn limits and the time deadlines, and comfy-opt does not restate them. comfy-opt declares in its description: the sampling limits it supports, execution controls with bounds inside Optimus's deadlines, and domain configuration (the analyst endpoint, a non-secret address, and frozen inputs, each a `{node_id, key}` pair the plugin enforces in Check against the parent tree). Optimus owns frozen files and directories, which arrive as supplied inputs. Domain configuration rejects unknown keys, names the offending field and is published as JSON Schema with its types, bounds and defaults, so a caller needs no copy of the models. The ComfyUI address is `COMFYUI_URL`, defaulting to `http://localhost:8188`, declared as environment for the hooks that reach ComfyUI. The analyst key is `COMFY_OPT_ANALYST_API_KEY`, declared as a secret for `analyze` and never recorded. Source: C1, R1, N2 and the contract's settings ownership table; existing architecture.

**Acceptance.** A form renders a sample-count control with its default and bounds from Optimus's published schema alone. A configuration with an unknown key is refused naming the key. The recorded provenance holds no key.

## Check

**K1 · Essential · Domain validity only.** Before a candidate renders, after Optimus's surface and syntax rules, the plugin returns every domain objection in one round. Objections cover:

- a frozen input changed from the parent, compared against the parent's tree;
- a project image path under `input/` that is no file;
- a `workflow.json` that is in UI format or cannot be read;
- with ComfyUI reachable, a `class_type` that is not installed, and a loader naming a model file that is not installed, with some of the installed names.

An objection names the node and key and the correction, and the path of the file when it has one. With ComfyUI unreachable the live-catalog objections are skipped with a warning and the execution then reports an infrastructure fact (F2). A low score, a missing subject, a style or any measured result is never an objection. Source: contract Validate row; existing architecture. Whether an objection may name a value now that no value is confidential is open (Q7).

**Acceptance.** Each listed case yields one objection naming its node and key. A workflow whose images would score badly yields none.

## Execution

**X1 · Essential · Execution of the candidate as written.** One execution submits the workflow to the operator's ComfyUI once per sample, waits for each to finish, retrieves every `SaveImage` output and probes that it decodes. Expected outputs are the workflow's `SaveImage` nodes, each keyed `(node id, output index)`. A missing file keeps its slot with a missing status. Execution interprets nothing about quality. Source: P1 Execute; existing runner.

**Acceptance.** An output that ComfyUI never produced appears as a missing slot, not as an absent record.

**X2 · Essential · Seeds.** The seed in the workflow is the seed used. Sample 1 submits the workflow's values unchanged. Later samples change only seed inputs, each to an integer in `0 .. 2^64 - 1` derived from that input's stored value and the sample index, and nothing else enters the derivation. A changed prompt therefore renders with the same seeds as the commit before it, and a repeated request reproduces the same seeds. Changing a seed is an edit the prescription must ask for. Source: existing model and intent; contract Control sampling row. Marked Essential as a proposal for the owner to confirm (Q1).

**Acceptance.** A prompt-only edit records the seeds of its parent. An edit of the seed input records a different seed. A repair within one try keeps its seeds.

**X3 · Contract · Sample count.** A request carries a sample count. Without one Optimus's default applies, and the plugin renders however many samples the request names, within the limits it declared. The execution reports the samples it realized. With no seed input the workflow renders once and the execution reports `single_realization`. Source: O2, O3, O4 sample controls; C4; existing `seed_replicas`.

**Acceptance.** A request for one sample renders one image. A request for four against a workflow with no seed input renders one and says why.

**X4 · Contract · Continuing the sequence.** A request for N more samples at a recorded revision carries the index at which to start. The plugin renders samples whose seeds continue the sequence of earlier samples at that revision and never repeat one, so additional evidence is new evidence. Source: C4; contract `first_sample_index`.

**Acceptance.** After four samples, two more at the same revision have sample indices 5 and 6 and seeds distinct from the first four.

**X5 · Essential · Rendering a revision.** `clo run --at <commit>` renders that revision's workflow without the operator's checkout changing. Optimus supplies a detached, read-only tree of the revision as the project directory and the revision's rubric in the request, and never the operator's checkout. The plugin reads the workflow and images from that tree, treats frozen files and directories as the supplied inputs the request names, and submits the graph to ComfyUI. ComfyUI holds no per-branch state: nothing is saved to its workflow library, so any revision reaches ComfyUI by submission and its images by upload. Source: O4; contract `project_dir`; existing runner.

**Acceptance.** With the operator on another branch with uncommitted work, a run at an older commit renders that commit's workflow and leaves the checkout untouched.

**X6 · Contract · Execution evidence.** Every attempt has its own writable evidence directory, assigned by Optimus, which the plugin never reuses or overwrites. It holds a status record (`running`, `complete` or `failed`, replaced atomically), the observation records, captured ComfyUI logs when available and each output at `outputs/sample-<s>/<node id>-<output index>/<file>`. Each output is reported with an evidence reference: a path relative to the evidence directory with forward slashes, never absolute and never escaping it, a media type and a `sha256:` digest. Each output also records its sample, node, output index, decoded flag and dimensions, each sample its seeds and graph digest, and the execution the project images uploaded. The layout changes additively. A reader reports a reference as exactly one of missing, unreadable, unsupported or mismatched. Source: G2, contract evidence references; existing run directory.

**Acceptance.** Re-reading a stored output against its recorded digest detects a changed file. Two executions never share a directory.

**X7 · Essential · Bounded work.** The whole of an `execute` call, every sample included, runs inside the deadline the request carries, and the plugin budgets its waits for ComfyUI within it. Each observer request has its own deadline inside the `analyze` call's. A wait the plugin itself bounds, such as a per-sample limit it declared as an execution control, is reported as `limit_exceeded`. A lapse of Optimus's deadline is Optimus's to record, and the plugin's `cancel` (H15) then interrupts the ComfyUI job, best effort. The plugin tolerates two calls in flight, because a repair may execute while an abandoned call is still stopping, and serializes its submissions to ComfyUI itself. Source: N1; contract hook rules; existing `run_timeout_s`, `analyst_timeout_s`.

**Acceptance.** A ComfyUI that never finishes ends the sample at the plugin's declared limit with a `limit_exceeded` fact naming the wait. An abandoned execution's job is interrupted when ComfyUI answers the interrupt.

## Observation

**B1 · Essential · Typed answers with availability.** For each question of the effective rubric the plugin answers once per subject of the question's scope: once per execution, once per sample or once per output. An answer is available, with exactly one finite value of the declared type satisfying its bounds or allowed values, or unavailable, with a reason. `false`, `0` and `""` are values. A value that is invalid, non-finite or undecodable is not recorded and its answer is unavailable. A question introduced later has no earlier answer, and never asked stays distinct from unavailable. The plugin never fills a default or estimates. Source: contract Measurement data; M1.

**Acceptance.** The conformance cases of the contract hold: two samples and three outputs with one execution question yield one answer and three output records; an undecodable image makes its answers unavailable and leaves siblings available.

**B2 · Essential · No default measurements.** The plugin takes no measurement the rubric did not request. With an empty rubric it still returns one record per output: identity, file, `sha256`, dimensions and decode status, with no answers, score or verdict. Source: M1, A1, contract conformance case "No requested measurements"; confirmed by the owner.

**Acceptance.** A directed change with four samples and an empty rubric shows four outputs and no number the plugin computed from the images.

**B3 · Contract · The `run` source.** The plugin answers `run` questions from facts and deterministic measures it already produces: execution and sample facts (sample count, seeds), output facts (dimensions, decoded, `sha256`) and the five image measures (sharpness, luminance mean, luminance spread, clipped dark fraction, clipped bright fraction). The plugin declares each as a measurement with an ID and a label (H1), and a `run` question names one by that ID. Source: contract Question fields and Domain description; existing objective metrics. Whether execution timing joins the set is open (Q5).

**Acceptance.** A rubric asking for sharpness as a float answers each decodable output with the same value a second run of the same image gives, and answers an undecodable output unavailable.

**B4 · Essential · The `vlm` source and its independence.** A `vlm` question is answered from one image, by one observer call with the question set for that image, through an OpenAI-compatible chat endpoint with a JSON-schema response built from the declared types and constraints. The observer sees the image and its questions and nothing else: no goal, strategy, prediction, other outputs or desired answers. A transport failure is retried after a wait and a schema mismatch is retried with the rejected answer fed back, each within a bounded budget. An exhausted budget, an unconfigured endpoint or an unset key leaves each affected answer unavailable with a reason, never halts and never discards the image. The observer may return commentary, which is retained as local evidence and never in Git. The observer owns its client and its own retry rules. Source: R1 domain observer; contract Analyze an image; ADR 0018.

**Acceptance.** An unreachable endpoint leaves `vlm` answers unavailable with the reason and the `run` answers present. A marker placed in the goal and in the proposer's hypothesis never appears in the observer's request.

**B5 · Contract · Shared analysis.** Outputs of one execution with identical bytes share one analysis per question and measurement context and each keeps its own output record and answer. The plugin sets `content_digest` and `measurement_context` on every output record, so two contexts are equivalent only when the strings are equal and any change to the endpoint, model or instruction text changes it. Reuse across executions happens only when Optimus supplies the earlier answer in the request, and an answer reused carries `reused_from`. Source: contract Reuse measurements and Output record fields; N3.

**Acceptance.** Two byte-identical outputs make one observer call and produce two answered output records.

**B6 · Contract · Provenance.** Each answer records what produced it: the plugin's package name and source revision, the measurement ID for a `run` answer, the settings that apply, including the observer's model identifier and instruction text identifier, and evidence references. Never a URL, a key or free text. Source: contract Observation fields; N3.

## Failure reporting

**F1 · Essential · Facts, not decisions.** The plugin reports what happened as failure facts: a responsibility (`candidate` or `infrastructure`), a kind, a bounded message, an optional diagnostic and the failing sample, output or node when known. A graph ComfyUI rejects is `invalid_candidate`. A node that fails at runtime is `execution_error`, and an execution that ends with no image is `no_usable_output`. Missing samples with usable output remaining are `partial_output`. A plugin-declared limit that lapsed is `limit_exceeded`. An unreachable ComfyUI or MCP server is `service_unavailable`, and a refused credential `authentication_failed`. Memory exhaustion is `resource_exhausted`, classified as candidate when the workflow's own settings caused it. The plugin does not decide to retry, repair, abandon or halt, and it does not turn a failed read into an empty result. A message states the failure and never quotes a rubric question. A failure to observe an answer is an unavailable answer with a reason, not a failure fact. Source: F1, F2; contract Failure facts; existing `Failure`.

**Acceptance.** A graph ComfyUI rejects reports `invalid_candidate` with the node and ComfyUI's message, and no execution outcome beyond the facts.

**F2 · Contract · Fault scope and infrastructure.** A fault confined to one sample stays on that sample, and the others render and are observed. A fault that spoiled every sample is reported at the execution. The responsibility field carries the distinction Optimus needs to halt on infrastructure and abandon on a candidate. Usable outputs survive a partial failure. Source: F2; contract Failure facts.

**Acceptance.** One sample failing at runtime in four leaves three outputs observable and the failed slot recorded with its kind and node.

**F3 · Contract · Failure detail for repair.** The facts reach the builder as mechanical failure details: kind, node id and ComfyUI's message for the failing node, bounded in length. Whether ComfyUI's own words are released in full or as fixed sentences is open (Q2). Source: R1 builder row; contract Failure facts; existing released feedback.

**F4 · Essential · Credentials stay out of records.** The analyst key, any credential embedded in an endpoint address and ComfyUI's echo of node input values are never written to a file, Git or a log. Source: G2, N2. This is hygiene within one trust domain, not a trust boundary.

**Acceptance.** A scan of every file a run writes finds neither the key nor the endpoint address.

## Domain guidance

**D1 · Essential · Guidance advises.** Guidance supplied for any role advises. It cannot set a threshold, change a target, authorize a retry, widen the surface, impose a ranking or end a search. Each role's guidance holds only what that role may receive: the builder's guidance never mentions the rubric, scores or evaluation. Source: P1 Extend role guidance, P2; R1.

**Acceptance.** A reviewer reading the builder's guidance finds no reference to measurement or evaluation. No guidance text contains a threshold.

**D2 · Contract · Builder guidance.** The builder is told: the workflow is one API-format file whose keys are node ids; how to create it, with a starting text-to-image graph; to change only what the prescription needs; that frozen inputs must not change; that a loader's `image` may name a project file under `input/`; that the seeds in the workflow are the seeds used and are changed only when the prescription asks; and which model files ComfyUI lists for the common loaders when ComfyUI answered. Source: existing builder guidance, reworded to remove any mention of scoring.

**D3 · Contract · Proposer guidance.** The proposer is told the levers a ComfyUI workflow offers and their observable effects (prompt, scalar parameters, model strength, model selection, rewiring, added nodes), that a model swap across families invalidates the settings around it, that a seed edit gives a different realization and is no improvement, that samples vary and a single image is weak evidence, how an edit that changes nothing visible reads, and how to word neutral questions about observable image properties. The input is the role guidance draft at `52f04ce:docs/agent-design.md`, of which only the content that advises survives. Source: P1 Advise the proposer; Optimus PRD Design basis. Which of the draft's vocabularies survive is open (Q3).

**D4 · Contract · Evaluator guidance.** The evaluator is told what each measurement means and where it fails: the five image measures and their definitions, that a `vlm` answer is one model's reading of one image, that identical images share an answer, that sample variation is not an effect of the edit, that seeds are fixed across edits so a difference follows the edit, how to tell an intervention that never ran from one that ran and disappointed using the diff, and the failure phases with their usual causes. Source: P1 Advise the evaluator; `52f04ce:docs/agent-design.md` failure patterns.

**D5 · Contract · Guidance is a product artifact.** Guidance ships as markdown in the plugin package and is rendered as plain text, once per role per operation, from the project tree with the rubric withheld, the effective settings, the declared environment and the operation. The same text carries no persona or role framing. Optimus routes it to the role. Layered user-editable skill files, trusted-tier mounting and an output-scrubbing transform from the draft are not carried forward. Source: contract Guidance; existing coding standards; one trust domain.

## Command line

**V1 · Contract · Workflow conversion.** `comfy-opt import <UI.json> --output FILE` converts a UI workflow to the API-format file a project holds, without prompting. It needs a reachable ComfyUI for widget names and order. Muted nodes are dropped, bypassed nodes are rewired through, and reroute and primitive nodes are resolved. A construct that cannot be converted faithfully (subgraphs, group nodes, node types missing from the catalog) fails with a structured error naming the node. An unreachable ComfyUI fails with a typed error. It writes FILE and nothing else and refuses an existing FILE. Every `comfy-opt` command prints a typed result as JSON on stdout or a `{code, message, details}` error as JSON on stderr with a non-zero exit, and error codes only grow. Source: existing import behavior and architecture. All other operations belong to `clo`.

**Acceptance.** Importing a representative UI export against a live ComfyUI yields a file ComfyUI accepts. Each unsupported construct fails naming its node and leaves no file.

## Acceptance scenarios

These exercise interactions that isolated requirements cannot. Scripted ComfyUI and observer responses establish control flow and contracts; only the live scenarios establish image quality.

| Scenario | Exercise | Required observation |
|---|---|---|
| X-A1 · Directed edit, default samples | `clo change` on a text-to-image project with an empty rubric. | Four outputs with identities and digests, a diff, no answer, summary or verdict. |
| X-A2 · Quick preview | The same request with a count of one. | One output. Nothing else differs. |
| X-A3 · Seeds across edits | A prompt-only change, then a change asking for a different seed. | The first renders the parent's seeds, the second new ones, and each commit records them. |
| X-A4 · Revision from another checkout | `clo run --at <older commit> --count 2` while the operator holds another branch with uncommitted work. | That commit's workflow renders, and no ref, commit or working file changes. |
| X-A5 · More samples | Two more samples at a revision that already has four. | Distinct realizations, a distinct batch, the original evidence untouched. |
| X-A6 · Partial failure | One of four samples fails at runtime. | Three usable outputs, the failed slot with phase and node, answers for the three. |
| X-A7 · Missing evidence | A rubric with a `vlm` question, a `run` question and a later-added question, with the observer unreachable. | The `run` answers present, the `vlm` answers unavailable with reasons, the later question absent from earlier tries. |
| X-A8 · Zero is a value | A float `run` question that answers `0.0`, a boolean answering `false` and a text answering `""`. | Three available answers with their types. |
| X-A9 · Invalid candidate | A change that edits a frozen input, names a missing model and then renders badly. | Check objections for the first two with installed names, none for the third. |
| X-A10 · Infrastructure | ComfyUI is stopped. | An infrastructure fact, no invented output, no candidate fault. |
| X-A11 · Identical images | Two samples produce the same bytes. | Two output records, one observer call. |
| X-A12 · Conversion | Import a UI export with a bypassed node, a reroute and a subgraph. | The first two convert and the subgraph fails naming its node. |

## Open questions for the owner

| ID | Question | Recommendation |
|---|---|---|
| Q1 | Are the Essential marks on seed fidelity (X2) and bounded work (X7) right? They carry existing behavior and were not stated by the owner. | Keep both Essential. |
| Q2 | Does the builder get ComfyUI's own error words, or fixed sentences? The wall that justified fixed sentences is gone and F1 lets mechanical failure details through. | Release the failing node's message, bounded in length, and keep the full text in local evidence. |
| Q3 | Which parts of the `52f04ce` draft survive: the mutation ladder, planner strategies, success classes and failure-responsibility list? | Carry facts and advice only. Drop the vocabularies Optimus's independent proposer and evaluator now own. The content of D3 and D4, and whether `extend_guidance` is used at all, waits for Optimus's first comparison of real guidance (E1). |
| Q4 | Do installed model files and node classes enter the published schema as choices? | Defer until the schema export (C1) is built. |
| Q5 | Does execution timing join the `run` measurements? The runner records none today. | Not until a rubric needs it. |
| Q6 | Does comfy-opt claim incremental delivery of samples and outputs (H12)? | Not at cutover. |
| Q7 | May a Check objection name a value? | Yes, where it helps the builder correct it. |
| Q8 | Do the 0.00 to 1.00 score anchors survive as observer guidance for a float question that declares those bounds? | Yes, only for such questions. |
