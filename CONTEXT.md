# comfy-opt

Domain vocabulary for the intended ComfyUI plugin. The running adapter still uses earlier terminology.

## Optimus terms

Used as Optimus defines them, never redefined here: try, change, optimization, candidate, surface, rubric, question, observation, availability, summary, target condition, sample, output, attempt, Check, repair, abandon, halt, evidence reference, proposer, builder, evaluator, caller. Optimus's evaluator is a role. comfy-opt has none.

## Language

**Plugin**:
The domain package that equips agents with ComfyUI skills, instructions and permitted MCP capabilities for work commissioned by Optimus.
_Avoid_: adapter, platform adapter (the retired API).

**Workflow**:
`workflow.json` at the project root, in ComfyUI API format. The artifact under study and, by default, its only editable file.
_Avoid_: template, graph (as a file name).

**UI workflow**:
LiteGraph JSON exported from ComfyUI's web UI. A supplied source for the builder to convert into a **Workflow**.

**Frozen input**:
A workflow input protected by policy across candidate edits and execution. Permission to vary other inputs cannot override that protection.

**Seed input**:
A workflow parameter that controls a source of randomness. Its value can come from an upstream node.

**Experiment control**:
An instruction specifying what must remain fixed or may vary across samples of a candidate.

**Verification status**:
The extent to which independent evidence corroborates the submitted configuration, job and outputs. A completed job can have incomplete verification.

**Locked parameter**:
A setting held constant for a particular comparison. The experiment can lock an otherwise editable parameter.

**Executor**:
The independent agent that conducts authorized renders and gathers evidence for the assigned revision.

**Sample**:
One render of a candidate under the assigned controls. A sample can yield several outputs and need not be an independent draw.
_Avoid_: replica, batch, generation, individual.

**Output**:
One image saved by a `SaveImage` node in one sample, keyed by node id and output index.
_Avoid_: image, when the identity matters.

**Project image**:
A file in the project, such as `input/photo.png`, that an image-loader node's `image` input names. The executor uploads it when the workflow runs.

**Dedupe group**:
Outputs of one execution with the same `sha256`. The observer analyzes a group once per question and each output keeps its own answer.

**Measurement**:
What answers a rubric question: a `run` source from verified execution facts, or a `vlm` source from the observer. The plugin takes no measurement the rubric did not ask for.

**Observer**:
The model-backed image reader behind `vlm` questions. It sees one image and its questions and nothing else. Optimus runs it in isolation as a measurement instrument.
_Avoid_: analyst, critic, judge.

**Execution evidence**:
What one execution leaves in the location Optimus assigned: a status record, observation records, ComfyUI logs and each output with its digest and dimensions.

**Failure fact**:
What the plugin reports about a failed execution, classified as candidate or infrastructure. Optimus decides what to do about it.

**Live ComfyUI**:
A running ComfyUI reachable over HTTP at `COMFYUI_URL`. The operator owns the process.

**MCP server**:
Artokun's `comfyui-mcp` server, through which agents perform all live ComfyUI operations.

## Relationships

- An execution concerns one revision of a **Workflow**. Each **Sample** can have zero or more **Outputs**.
- The **Observer** answers `vlm` questions for one **Output** at a time. The plugin answers `run` questions from facts it already holds.
- The rubric, its summaries and the target conditions live in the project and in Optimus, not in comfy-opt.

## Disambiguation rules

- "candidate" is Optimus's term for a proposed revision. A sample is never a candidate.
- "evaluator" is Optimus's role. The model that reads images is the **Observer**.
- Bare "validate" is banned unless qualified: Optimus's Check or a schema parse (`model_validate` at load).
- Goal, goal axis, output check, results manifest, seed replica, batch, comparable output, analyst skipped, evaluator identity, feedback and plugin evaluator belong to the retired design and are not used.
