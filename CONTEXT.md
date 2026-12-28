# comfy-opt

Domain vocabulary for the intended ComfyUI plugin. The running adapter still uses earlier terminology.

## Optimus terms

Optimus defines branch, iteration, change, try, exploration, run, sample, output, rubric, question, observation, summary, condition, Check and repair. One iteration is one attempted change. A directed change and an exploration try each have a card. An iteration can have several runs.

## Language

**Plugin**:
The domain package that equips agents with ComfyUI skills, instructions and configured MCP tools for work commissioned by Optimus.
_Avoid_: adapter, platform adapter (the retired API).

**Workflow**:
The API-format `workflow.json` in the working directory. The artifact under study and, by default, the only file the builder edits.
_Avoid_: template, graph (as a file name).

**UI workflow**:
LiteGraph JSON exported from ComfyUI's web UI. A supplied source for the builder to convert into a **Workflow**.

**Frozen input**:
A workflow input protected by policy across candidate edits and execution. Permission to vary other inputs cannot override that protection.

**Seed input**:
A workflow parameter that controls a source of randomness. Its value can come from an upstream node.

**Experiment control**:
An instruction specifying what must remain fixed or may vary across samples of a candidate.

**Locked parameter**:
A setting held constant for a particular comparison. The experiment can lock an otherwise editable parameter.

**Executor**:
The agent that runs the assigned workflow and reports how many of the requested samples it realized, their settings, files and failures. Its report is the run record.

**Sample**:
One render of a candidate under the assigned controls. A sample can yield several outputs and need not be an independent draw.
_Avoid_: replica, batch, generation, individual.

**Output**:
One image file produced by a sample, named relative to the run’s output directory.
_Avoid_: image, when the identity matters.

**Supplied image**:
An image the operator supplies by local path. Optimus records the reference. The builder uploads the image when used and records ComfyUI’s returned name in the workflow. The executor can restore a missing upload from that path under the same name.

**Answer source**:
A `run` question asks for a measurement from the run report or its files. A `vlm` question asks for judgment about one output.

**Measurement**:
A deterministic answer that the plugin’s `observe` hook produces for a requested subject in either execution mode.

**Observer**:
The agent that answers the judgment questions for one image.

**Execution evidence**:
The run report and the files produced at the assigned output destination. A failed sample can have settings and an error with no files.

**Failure fact**:
The cause of a candidate or infrastructure failure, with the affected sample or output when known. Optimus decides what to do next.

**Live ComfyUI**:
A running ComfyUI reachable over HTTP at `COMFYUI_URL`. The operator owns the process.

**MCP server**:
Artokun's `comfyui-mcp` server, through which agents perform all live ComfyUI operations.

## Relationships

- An iteration’s **Workflow** stays the same across additional runs. Each run has its own **Samples** and **Outputs**.
- The **Executor** reports settings and files even when no questions were asked.
- The **Observer** judges an image. The evaluator interprets the intervention and its results. Optimus owns summaries and goal assessment.
