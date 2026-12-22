# comfy-opt

The Optimus domain plugin for ComfyUI image workflows. Optimus owns the loop, the roles and the records; comfy-opt owns what is specific to ComfyUI: what a workflow change can be, whether a candidate is valid, how to render it and what can be observed about the images. The [product requirements](docs/PRD.md) own the intended behavior. This file owns the terms.

## Optimus terms

Used as Optimus defines them, never redefined here: try, change, optimization, candidate, surface, rubric, question, observation, availability, summary, target condition, sample, output, attempt, Check, repair, abandon, halt, evidence reference, proposer, builder, evaluator, caller. Optimus's evaluator is a role. comfy-opt has none.

## Language

**Plugin**:
comfy-opt as the Optimus domain plugin: the hooks Optimus calls to describe, advise, validate, execute and observe.
_Avoid_: adapter, platform adapter (the retired API).

**Workflow**:
`workflow.json` at the project root, in ComfyUI API format. The artifact under study and, by default, its only editable file.
_Avoid_: template, graph (as a file name).

**UI workflow**:
LiteGraph JSON saved by ComfyUI's web UI. Never edited or executed; `comfy-opt import` converts it to a **Workflow**.

**Frozen input**:
A `{node_id, key}` pair in the plugin policy that the builder may not change. Frozen means only that.

**Seed input**:
An integer workflow input that is a random seed, found by its name or by the node catalog's `control_after_generate` mark.

**Sample**:
One render of the workflow. Samples after the first change only seed inputs. Samples are realizations of one candidate, not candidates.
_Avoid_: replica, batch, generation, individual.

**Output**:
One image saved by a `SaveImage` node in one sample, keyed by node id and output index.
_Avoid_: image, when the identity matters.

**Project image**:
A file in the project, such as `input/photo.png`, that an image-loader node's `image` input names. The plugin uploads it when the workflow runs.

**Dedupe group**:
Outputs of one execution with the same `sha256`. The observer analyzes a group once per question and each output keeps its own answer.

**Measurement**:
What answers a rubric question: a `run` source from facts and deterministic measures the plugin produces, or a `vlm` source from the observer. The plugin takes no measurement the rubric did not ask for.

**Observer**:
The model-backed image reader behind `vlm` questions. It sees one image and its questions and nothing else. It is a measurement instrument, not an Optimus role.
_Avoid_: analyst, critic, judge.

**Execution evidence**:
What one execution leaves in the location Optimus assigned: a status record, observation records, ComfyUI logs and each output with its digest and dimensions.

**Failure fact**:
What the plugin reports about a failed execution, classified as candidate or infrastructure. Optimus decides what to do about it.

**Live ComfyUI**:
A running ComfyUI reachable over HTTP at `COMFYUI_URL`. Required throughout; comfy-opt duplicates nothing ComfyUI exposes. The operator owns the process.

**MCP server**:
The `comfyui-mcp` npm package, reached only through the facade.

**Scaffold check**:
The read-only probe of ComfyUI and the project that Optimus's `clo scaffold-check` calls. Never at the start of a run.

## Relationships

- A **Try** or a `clo run` renders one **Workflow** as one or more **Samples**, each holding **Outputs**.
- The **Observer** answers `vlm` questions for one **Output** at a time. The plugin answers `run` questions from facts it already holds.
- The rubric, its summaries and the target conditions live in the project and in Optimus, not in comfy-opt.

## Disambiguation rules

- "candidate" is Optimus's term for a proposed revision. A sample is never a candidate.
- "evaluator" is Optimus's role. The model that reads images is the **Observer**.
- Bare "validate" is banned unless qualified: **Scaffold check**, Optimus's Check, or a schema parse (`model_validate` at load).
- Goal, goal axis, output check, results manifest, seed replica, batch, comparable output, analyst skipped, evaluator identity, feedback and plugin evaluator belong to the retired design and are not used.
