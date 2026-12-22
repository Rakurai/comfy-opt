# comfy-opt product requirements

comfy-opt is the Optimus domain plugin for ComfyUI image workflows. It supplies the ComfyUI expertise for the loop Optimus governs: what a workflow change can be, whether a candidate is valid, how to render it and what can be observed about the images. An operator can change a workflow in words, search for a better one under a goal, or render a revision and look at its outputs. comfy-opt executes, measures and advises. Optimus governs the process and records it. The caller commissions the work and decides what to adopt. Nothing in comfy-opt ranks candidates, recommends one or decides when to stop.

This document is the authority for comfy-opt's intended behavior, contracts and terminology. It describes where the product is going. The [Optimus product requirements](https://github.com/Rakurai/optimus/blob/6c025bf/docs/PRD.md) and the [plugin contract](https://github.com/Rakurai/optimus/blob/6c025bf/docs/plugin-contract.md) (commit `6c025bf`) outrank it, and a conflict is a defect here. [Architecture](architecture.md) describes how the code is built and [model](model.md) the semantics of its computations; both describe the implementation until it catches up with this document. **Essential** requirements protect the product's purpose or the integrity of its results, and a cleanup or simplification may not remove one. **Contract** requirements are agreements another party depends on: Optimus, a plugin author, a reader of local evidence or an operator running the CLI. A contract changes by agreement with its consumers. Each requirement names its source: an unprefixed ID such as O4, R1 or C4 is an Optimus PRD requirement, "contract" names a row of the plugin contract, and "existing" names behavior this repository has today and still wants. A requirement qualified by an open question or an Optimus gap is tested provisionally at the recommended behavior.

Earlier adapter, record and layout formats carry no compatibility obligation. Moving to the redesigned Optimus is a cutover, not a migration. These replace existing behavior:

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

Optimus's terms are used as it defines them: try, change, optimization, rubric, observation, availability, sample, output, attempt, Check, repair, abandon, halt, evidence reference. comfy-opt adds:

| Term | Meaning |
|---|---|
| Workflow | `workflow.json` at the project root, in ComfyUI API format: node ids mapping to `{"class_type", "inputs"}`, where an input is a value or a connection `["<node id>", <output index>]`. The artifact under study and, by default, its only editable file. |
| UI workflow | LiteGraph JSON saved by ComfyUI's web UI. Never executed; `comfy-opt import` converts it. |
| Frozen input | A `{node_id, key}` pair in the plugin policy that the builder may not change. |
| Seed input | An integer workflow input, not a boolean and not a connection, whose key is `seed`, `noise_seed` or `rand_seed` (case-insensitive) or which the node catalog marks `control_after_generate`. |
| Sample | One render of the workflow. Samples after the first change only seed inputs. Samples are realizations of one candidate, not candidates. |
| Output | One image saved by a `SaveImage` node in one sample, keyed by node id and output index. |
| Project image | A regular file in the project, such as `input/photo.png`, that a `LoadImage` or `LoadImageMask` node's `image` input names. |
| Dedupe group | Outputs of one execution with the same `sha256`. |
| Observer | The model-backed image reader behind `vlm` questions. It is a measurement instrument, not an Optimus role. |
| Measurement | A deterministic or model-produced answer source for a question: `run` or `vlm`. |

The terms goal, goal axis, output check, results manifest, seed replica, batch, has-comparable-output, analyst skipped, evaluator identity, feedback and plugin evaluator belong to the retired design and are removed from `CONTEXT.md`.

## Plugin hooks

Each row is a capability of the plugin contract and what comfy-opt does for it. Hook names, signatures and call order are Optimus's to define (gap G7). The table is a **Contract** with Optimus: comfy-opt implements every required row and the optional rows marked supported.

| ID | Contract capability | Level | comfy-opt behavior | Source |
|---|---|---|---|---|
| H0 | Project setup | Required | Supplies the starting manifest in memory with no ComfyUI contact. A started project needs no edit before its first request. | O1; existing `bootstrap` |
| H1 | Describe the domain | Required | Declares the workflow as the artifact and surface, the project images as inputs, `COMFYUI_URL` and the analyst key variable as environment, policy and process settings with types, bounds and defaults, and the measurements it can answer (B3). | P1; W3 |
| H2 | Advise the proposer | Required | Supplies guidance of D3. | P1; D3 |
| H3 | Support the builder | Required | Supplies guidance of D2 and the Check of K1. | P1; D2, K1 |
| H4 | Validate the candidate | Required | Returns objections for domain validity (K1). Never objects to quality. | P1; K1 |
| H5 | Execute | Required | Renders the workflow (X1) and reports sample and output identities and failure facts (F1). | P1; X1 |
| H6 | Observe | Required | Answers the rubric's `run` and `vlm` questions (B1) for each output, sample or execution. | P1; B1 |
| H7 | Advise the evaluator | Required | Supplies guidance of D4. | P1; D4 |
| H8 | Retain local evidence | Required | Writes the evidence layout of X6. | P1; X6 |
| H9 | Discover resources | Optional, supported | Converts a UI workflow (V1) and reports the node catalog and installed model files from a live ComfyUI as choices. Whether the choices enter the published schema is open (Q4). | P1; existing import |
| H10 | Extend role guidance | Optional, open | Reversal strategies, failure patterns and sample-variation advice beyond the base guidance (D3, D4). Open (Q3). | P1 |
| H11 | Control sampling | Optional, supported | Accepts a requested count, reports realized seeds and reports a single realization when no seed input exists (X3, X4). | P1; C4 |
| H12 | Report incremental results | Optional, not claimed | Sample and output progress while an execution runs. Open (Q6). | C3 |
| H13 | Analyze an image | Optional, supported | The observer of B4. | P1 |
| H14 | Reuse measurements | Optional, supported | Shares one analysis among identical images (B5). | P1 |

## Workflow and project

**W1 · Essential · One workflow file.** The project's artifact is `workflow.json`. What the file holds is what runs. The plugin submits it as written apart from seed inputs in samples after the first (X2) and the upload names of project images (W2). A UI workflow in its place is refused with a message naming `comfy-opt import`. The builder may create and edit the file. Source: existing architecture and model; O2 surface rules.

**Acceptance.** An edit to a prompt changes only that prompt in the submitted graph. A `workflow.json` in UI format is refused before any render.

**W2 · Contract · Project images.** A project image is uploaded to ComfyUI once per execution under a name derived from its content digest, the loader node is pointed at the uploaded name for the submission only, and the node, path and digest are recorded. Any other value of an `image` input is left to ComfyUI. Source: existing model.

**Acceptance.** Two nodes naming one file cause one upload. The recorded digest matches the file at the executed revision.

**W3 · Contract · Plugin settings.** Settings that vary per request or project (frozen inputs, default sample count, analyst endpoint) live in the plugin policy. Process settings (output root, timeouts) live in the plugin configuration. Both reject unknown keys, name the offending field and are published as JSON Schema with their types, bounds and defaults so a caller needs no copy of the models. The ComfyUI address is `COMFYUI_URL`, defaulting to `http://localhost:8188`. The analyst key is read from `COMFY_OPT_ANALYST_API_KEY` and is never stored. Source: C1 and the contract's configuration rows; existing architecture. The exact split between Optimus's policy and the plugin's is gap G6.

**Acceptance.** A form renders a sample-count control with its default and bounds from the schema alone. The default the form shows is the default the plugin applies.

## Check

**K1 · Essential · Domain validity only.** Before a candidate renders, after Optimus's surface and syntax rules, the plugin returns every domain objection in one round. Objections cover:

- a frozen input changed from the parent;
- a project image path under `input/` that is no file;
- a `workflow.json` that is in UI format or cannot be read;
- with ComfyUI reachable, a `class_type` that is not installed, and a loader naming a model file that is not installed, with some of the installed names.

An objection names the node and key and the correction. With ComfyUI unreachable the live-catalog objections are skipped with a warning and the execution then reports an infrastructure fact (F2). A low score, a missing subject, a style or any measured result is never an objection. Source: contract Validate row; existing architecture. Whether an objection may name a value now that no value is confidential is open (Q7).

**Acceptance.** Each listed case yields one objection naming its node and key. A workflow whose images would score badly yields none.

## Execution

**X1 · Essential · Execution of the candidate as written.** One execution submits the workflow to the operator's ComfyUI once per sample, waits for each to finish, retrieves every `SaveImage` output and probes that it decodes. Expected outputs are the workflow's `SaveImage` nodes, each keyed `(node id, output index)`. A missing file keeps its slot with a missing status. Execution interprets nothing about quality. Source: P1 Execute; existing runner.

**Acceptance.** An output that ComfyUI never produced appears as a missing slot, not as an absent record.

**X2 · Essential · Seeds.** The seed in the workflow is the seed used. Sample 1 submits the workflow's values unchanged. Later samples change only seed inputs, each to an integer in `0 .. 2^64 - 1` derived from that input's stored value and the sample index, and nothing else enters the derivation. A changed prompt therefore renders with the same seeds as the commit before it, and a repeated request reproduces the same seeds. Changing a seed is an edit the prescription must ask for. Source: existing model and intent; contract Control sampling row. Marked Essential as a proposal for the owner to confirm (Q1).

**Acceptance.** A prompt-only edit records the seeds of its parent. An edit of the seed input records a different seed. A repair within one try keeps its seeds.

**X3 · Contract · Sample count.** A request carries a sample count. Without one the plugin policy's default applies (four, minimum one). The execution reports the requested and actual counts. With no seed input the workflow renders once and the execution reports that single realization as a limitation. Source: O2, O3, O4 sample controls; C4; existing `seed_replicas`.

**Acceptance.** A request for one sample renders one image. A request for four against a workflow with no seed input renders one and says why.

**X4 · Contract · Continuing the sequence.** A request for N more samples at a recorded revision renders samples whose seeds continue the sequence of earlier samples at that revision and never repeat one, so additional evidence is new evidence. The plugin needs the index at which to start (gap G2). Source: C4.

**Acceptance.** After four samples, two more at the same revision have sample indices 5 and 6 and seeds distinct from the first four.

**X5 · Essential · Rendering a revision.** `clo run --at <commit>` renders that revision's workflow without the operator's checkout changing. comfy-opt needs from Optimus a readable tree of the revision, holding the workflow, its project images and its rubric. It reads the workflow and images from that tree and submits the graph to ComfyUI. ComfyUI holds no per-branch state: nothing is saved to its workflow library, so any revision reaches ComfyUI by submission and its images by upload. Source: O4; existing runner. The tree's form is gap G1.

**Acceptance.** With the operator on another branch with uncommitted work, a run at an older commit renders that commit's workflow and leaves the checkout untouched.

**X6 · Contract · Execution evidence.** Every execution has its own location, assigned by Optimus, which the plugin never reuses or overwrites. It holds a status record (`running`, `complete` or `failed`, replaced atomically), the observation records, captured ComfyUI logs when available and each output at `outputs/sample-<s>/<node id>-<output index>/<file>`. Each output records its sample, node, output index, file, `sha256`, decoded flag and dimensions. Each sample records its seeds and graph digest, and the execution records the project images uploaded. The layout carries a version and changes additively. Readers distinguish missing, unreadable, unsupported and mismatched evidence. Source: G2, P1 Retain row; existing run directory.

**Acceptance.** Re-reading a stored output against its recorded digest detects a changed file. Two executions never share a directory.

**X7 · Essential · Bounded work.** The wait for ComfyUI and each observer request have a deadline; the plugin reports which one was exhausted. Source: N1; existing `run_timeout_s`, `analyst_timeout_s`.

**Acceptance.** A ComfyUI that never finishes ends the sample at its deadline with a runtime fact naming the wait.

## Observation

**B1 · Essential · Typed answers with availability.** For each question of the effective rubric the plugin answers once per subject of the question's scope: once per execution, once per sample or once per output. An answer is available, with exactly one finite value of the declared type satisfying its bounds or allowed values, or unavailable, with a reason. `false`, `0` and `""` are values. A value that is invalid, non-finite or undecodable is not recorded and its answer is unavailable. A question introduced later has no earlier answer, and never asked stays distinct from unavailable. The plugin never fills a default or estimates. Source: contract Measurement data; M1.

**Acceptance.** The conformance cases of the contract hold: two samples and three outputs with one execution question yield one answer and three output records; an undecodable image makes its answers unavailable and leaves siblings available.

**B2 · Essential · No default measurements.** The plugin takes no measurement the rubric did not request. With an empty rubric it still returns one record per output: identity, file, `sha256`, dimensions and decode status, with no answers, score or verdict. Source: M1, A1, contract conformance case "No requested measurements".

**Acceptance.** A directed change with four samples and an empty rubric shows four outputs and no number the plugin computed from the images.

**B3 · Contract · The `run` source.** The plugin answers `run` questions from facts and deterministic measures it already produces: execution and sample facts (sample count, seeds), output facts (dimensions, decoded, `sha256`) and the five image measures (sharpness, luminance mean, luminance spread, clipped dark fraction, clipped bright fraction). Each is versioned. The plugin declares this set (H1). Source: contract Question fields; existing objective metrics. How a question names one of them is gap G3. Whether execution timing joins the set is open (Q5).

**Acceptance.** A rubric asking for sharpness as a float answers each decodable output with the same value a second run of the same image gives, and answers an undecodable output unavailable.

**B4 · Essential · The `vlm` source and its independence.** A `vlm` question is answered from one image, by one observer call with the question set for that image, through an OpenAI-compatible chat endpoint with a JSON-schema response built from the declared types and constraints. The observer sees the image and its questions and nothing else: no goal, strategy, prediction, other outputs or desired answers. A transport failure is retried after a wait and a schema mismatch is retried with the rejected answer fed back, each within a bounded budget. An exhausted budget, an unconfigured endpoint or an unset key leaves each affected answer unavailable with a reason, never halts and never discards the image. The observer may return commentary, which is retained as local evidence and never in Git. The observer owns its client and its own retry rules. Source: R1 domain observer; contract Analyze an image; ADR 0018.

**Acceptance.** An unreachable endpoint leaves `vlm` answers unavailable with the reason and the `run` answers present. A marker placed in the goal and in the proposer's hypothesis never appears in the observer's request.

**B5 · Contract · Shared analysis.** Outputs of one execution with identical bytes share one analysis per question and measurement context and each keeps its own output record and answer. Reuse across executions happens only when Optimus supplies the earlier answer (gap G2). Source: contract Reuse measurements; N3.

**Acceptance.** Two byte-identical outputs make one observer call and produce two answered output records.

**B6 · Contract · Provenance.** Each answer records identifiers of what produced it: plugin version, measurement version, observer model identifier, observer prompt version and settings, and an evidence reference. Never a URL, a key or free text. Source: contract Observation fields; N3.

## Failure reporting

**F1 · Essential · Facts, not decisions.** The plugin reports what happened: phase (`submit`, `runtime`, `unreachable`, `decode`, `mcp`), code, failed node id and ComfyUI's message for that node. It does not decide to retry, repair, abandon or halt, and it does not turn a failed read into an empty result. Source: F1, F2; existing `Failure`.

**Acceptance.** A graph ComfyUI rejects reports `submit`, the node and ComfyUI's message, and no execution outcome beyond the facts.

**F2 · Contract · Fault scope and infrastructure.** A fault confined to one sample stays on that sample, and the others render and are observed. A fault that spoiled every sample is reported at the execution. An unreachable ComfyUI and an unusable tool interface are reported as infrastructure facts, distinct from facts about the candidate, so Optimus can halt instead of abandoning. Usable outputs survive a partial failure. Source: F2; existing comparable-output rules. How the distinction is carried is gap G4.

**Acceptance.** One sample failing at runtime in four leaves three outputs observable and the failed slot recorded with its phase.

**F3 · Contract · Failure detail for repair.** The facts reach the builder as mechanical failure details: phase, node id, code and ComfyUI's message for the failing node. Whether ComfyUI's own words are released in full or as fixed sentences is open (Q2). Source: R1 builder row; existing released feedback.

**F4 · Essential · Credentials stay out of records.** The analyst key, any credential embedded in an endpoint address and ComfyUI's echo of node input values are never written to a file, Git or a log. Source: G2, N2. This is hygiene within one trust domain, not a trust boundary.

**Acceptance.** A scan of every file a run writes finds neither the key nor the endpoint address.

## Domain guidance

**D1 · Essential · Guidance advises.** Guidance supplied for any role advises. It cannot set a threshold, change a target, authorize a retry, widen the surface, impose a ranking or end a search. Each role's guidance holds only what that role may receive: the builder's guidance never mentions the rubric, scores or evaluation. Source: P1 Extend role guidance, P2; R1.

**Acceptance.** A reviewer reading the builder's guidance finds no reference to measurement or evaluation. No guidance text contains a threshold.

**D2 · Contract · Builder guidance.** The builder is told: the workflow is one API-format file whose keys are node ids; how to create it, with a starting text-to-image graph; to change only what the prescription needs; that frozen inputs must not change; that a loader's `image` may name a project file under `input/`; that the seeds in the workflow are the seeds used and are changed only when the prescription asks; and which model files ComfyUI lists for the common loaders when ComfyUI answered. Source: existing builder guidance, reworded to remove any mention of scoring.

**D3 · Contract · Proposer guidance.** The proposer is told the levers a ComfyUI workflow offers and their observable effects (prompt, scalar parameters, model strength, model selection, rewiring, added nodes), that a model swap across families invalidates the settings around it, that a seed edit gives a different realization and is no improvement, that samples vary and a single image is weak evidence, how an edit that changes nothing visible reads, and how to word neutral questions about observable image properties. The input is the role guidance draft at `52f04ce:docs/agent-design.md`, of which only the content that advises survives. Source: P1 Advise the proposer; Optimus PRD Design basis. Which of the draft's vocabularies survive is open (Q3).

**D4 · Contract · Evaluator guidance.** The evaluator is told what each measurement means and where it fails: the five image measures and their definitions, that a `vlm` answer is one model's reading of one image, that identical images share an answer, that sample variation is not an effect of the edit, that seeds are fixed across edits so a difference follows the edit, how to tell an intervention that never ran from one that ran and disappointed using the diff, and the failure phases with their usual causes. Source: P1 Advise the evaluator; `52f04ce:docs/agent-design.md` failure patterns.

**D5 · Contract · Guidance is a product artifact.** Guidance ships as versioned markdown in the plugin package and is rendered with typed inputs. Optimus routes it to the role. Layered user-editable skill files, trusted-tier mounting and an output-scrubbing transform from the draft are not carried forward. Source: existing coding standards; one trust domain. The delivery mechanism is gap G5.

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

## Gaps for Optimus

The plugin contract is silent or ambiguous on these. They are recorded for Optimus, not decided here.

| ID | Gap | What comfy-opt needs |
|---|---|---|
| G1 | How a plugin receives a revision for `clo run --at` | A readable tree of the revision, not the operator's checkout. The recommendation is a detached, read-only checkout passed as the plugin's project directory, as an optimization's linked checkout is today. |
| G2 | How a plugin learns the sample sequence and earlier answers | A starting sample index for N more samples and, for sharing across batches, the earlier answers for identical bytes. |
| G3 | How a `run` question names a measurement | The question fields are ID, text, type, source, scope and bounds. None names which of a plugin's `run` measurements is requested. |
| G4 | How a plugin marks a failure as infrastructure rather than candidate | F2 depends on the classification and the contract names failure facts without a vocabulary. |
| G5 | How guidance is delivered | Static text or a function of context (the artifact, the installed models), and whether it is read once or per call. |
| G6 | Which settings Optimus's policy owns and which the plugin's | Sample count default, analyst endpoint, timeouts and frozen inputs sit on either side of that line. |
| G7 | Hook names, signatures, ordering and sync or async | None is given. ADR 0015's facade design depends on the answer. |
| G8 | What an `evidence reference` is | The plugin writes a layout (X6) and Optimus records a pointer. The pointer's shape, relative to what root, and the integrity field are unspecified. |
| G9 | Whether `clo run` with an empty rubric keeps a plugin's deterministic measurements | The Optimus PRD's Design basis says `run` retains deterministic domain measurements while the contract says no requested measurement yields no implicit answer. B2 follows the contract. |

## Open questions for the owner

| ID | Question | Recommendation |
|---|---|---|
| Q1 | Are the Essential marks on seed fidelity (X2) and bounded work (X7) right? They carry existing behavior and were not stated by the owner. | Keep both Essential. |
| Q2 | Does the builder get ComfyUI's own error words, or fixed sentences? The wall that justified fixed sentences is gone and F1 lets mechanical failure details through. | Release the failing node's message, bounded in length, and keep the full text in local evidence. |
| Q3 | Which parts of the `52f04ce` draft survive: the mutation ladder, planner strategies, success classes and failure-responsibility list? | Carry facts and advice only. Drop the vocabularies Optimus's independent proposer and evaluator now own. |
| Q4 | Do installed model files and node classes enter the published schema as choices? | Defer until the schema export (C1) is built. |
| Q5 | Does execution timing join the `run` measurements? The runner records none today. | Not until a rubric needs it. |
| Q6 | Does comfy-opt claim incremental delivery of samples and outputs (H12)? | Not at cutover. |
| Q7 | May a Check objection name a value? | Yes, where it helps the builder correct it. |
| Q8 | Do the 0.00 to 1.00 score anchors survive as observer guidance for a float question that declares those bounds? | Yes, only for such questions. |
