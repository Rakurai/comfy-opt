# comfy-opt product requirements

This document describes the intended product. [Architecture](architecture.md) and [model](model.md) describe the running adapter. **Essential** requirements protect what the operator can accomplish. **Contract** requirements describe behavior that Optimus and callers rely on.

The [Optimus PRD](https://github.com/Rakurai/optimus/blob/main/docs/PRD.md) governs the process. Its [plugin contract](https://github.com/Rakurai/optimus/blob/main/docs/plugin-contract.md) and [caller contract](https://github.com/Rakurai/optimus/blob/main/docs/caller-contract.md) own the exchanges and their exact names and shapes. The [observation request](https://github.com/Rakurai/optimus/blob/main/docs/fixtures/plugin/observation-request.json) and [iteration with an additional run](https://github.com/Rakurai/optimus/blob/main/docs/fixtures/caller/iteration-more.json) illustrate both sides of one run.

## Purpose

The operator can direct a change in words, delegate a sequence of experiments toward a goal or generate more images from an earlier iteration. A directed change has an instruction and optional questions. A goal belongs to an exploration. Both use the same process to build, check and render a workflow.

Optimus coordinates the work, owns the search and records the state of workflows, runs and explorations. Trellis presents that state and the actions Optimus offers. Optimus reports the choices without ranking them. The operator decides what to adopt. comfy-opt supplies the ComfyUI expertise, agent equipment and measurements. Optimus and Trellis can work with unfamiliar nodes without knowing ComfyUI conventions.

The scope is image workflows on a ComfyUI the operator starts and maintains. Installation, process management, model downloads, training, destructive queue operations, video, parallel candidate search, exporting back to UI format and rescoring old outputs without another run are outside scope.

## Domain expertise

**A1 · Essential · Agents operate ComfyUI through Artokun’s MCP server.** Agents use the upstream tools directly for conversion, discovery, uploads, submission, monitoring, retrieval and diagnostics. A builder can inspect the published interface of an unfamiliar node and look up installed models. An executor can run the resulting workflow and collect its images.

**A2 · Essential · Own as little code as possible.** Use the upstream skills and tools, general role prompts and Optimus runtime. Supply focused ComfyUI instructions where those leave a gap. Keep custom work tied to an operator need, such as identifying an edit to a frozen input or measuring an image for a requested question.

**Acceptance.** Given a custom noise node whose published interface describes its control, the agents can use it and choose how to vary it without a plugin release or a new list of recognized names.

**A3 · Contract · Equipment.** comfy-opt configures skills, tools and instructions for each assignment. Installing and configuring the plugin equips the agents to use its servers. Optimus owns model choice, credentials, conversations, limits and usage reporting.

**A4 · Essential · Distinct assignments.** The proposer chooses an intervention during an exploration. The builder implements the instruction or proposal. The executor renders and reports. The observer answers questions about an image. The evaluator interprets the change and its results. Optimus chooses useful context and feedback for each assignment, limiting bias as the task allows.

## What callers can discover

**H1 · Contract · Domain description.** Publish the workflow, editable surface, optional inputs, environment, domain settings, execution controls, sampling capabilities, question templates and available measurements. Declare agent execution. The operator can fill in a form from the choices, bounds and defaults Optimus publishes.

**H9 · Contract · Live resources.** Agents can look up installed nodes and models through MCP. When a resource is unavailable, give the reason so the operator or builder can act on it.

**H12 · Contract · Progress.** The operator can follow work on the same iteration from acceptance through completion, failure or stop. Optimus supplies the current phase and the run’s output directory. Images are available there as they appear.

## Workflow and project

**W1 · Essential · One workflow.** The artifact is the project’s API-format `workflow.json`, by default the only file the builder edits. The operator can open the editable workflow of any iteration that produced one, including a failed change. Editing that copy leaves recorded work and the branch’s current workflow intact.

**V1 · Contract · First change.** A new project starts with no iteration. The operator can describe a workflow from scratch or supply a UI export as an optional file with an instruction such as “Establish the workflow from this.” The builder uses MCP to convert the supplied graph inline, keeps the input intact and writes the API workflow. The ordinary Check and execution process follows.

**Acceptance.** A supplied export with bypassed nodes, reroutes and primitive inputs produces a workflow with the intended connections and values. If conversion cannot resolve a connection, the builder can identify the affected node and input from the diagnostic. The accepted change remains visible with its outcome.

**W2 · Contract · Project images.** A loader can name a supplied file under `input/`. The executor uploads each distinct project image once per execution, uses the returned name in submissions and reports the substitution in sample settings. Other image references retain their ComfyUI meaning.

**Acceptance.** Two loaders using the same project file share one upload. The editable workflow keeps the project path.

**W3 · Contract · Settings.** Declare the supplied image directory and UI export, supported sampling limits and typed execution controls. Identify each frozen workflow input by node and input name. Publish applicable bounds and defaults. Name unknown or invalid fields and explain the correction. The MCP connection uses `COMFYUI_URL`, defaulting to `http://localhost:8188`. Optimus supplies the operation’s sample count and work limits.

## Check

**K1 · Essential · Local validity.** After Optimus checks the editable surface and syntax, report every local domain objection together. Compare frozen inputs with the parent workflow, require referenced project images under `input/` to be files and object to unreadable workflows and UI exports in place of the API workflow. Name the file, node, input, useful value and correction where applicable. For a UI export, explain how to supply it to the builder.

**Acceptance.** With ComfyUI offline, one Check round identifies both a changed frozen input and a missing project image. The builder can correct both at once. ComfyUI reports a missing installed node or model at submission. Poor image quality belongs to evaluation.

## Runs and samples

**X1 · Essential · Render the assigned workflow.** The executor uses the workflow and supplied inputs for the iteration, submits one graph per sample and collects the images saved by its `SaveImage` nodes in the assigned output directory. One sample may produce several files or none.

**X2 · Essential · More draws from the same workflow.** Seeds are ordinary workflow parameters. For repeated generation, apply these priorities in order.

1. Inputs the operator freezes stay fixed across edits and execution.
2. Experiment controls specify what stays fixed and what may vary. The operator supplies controls for a directed change. During exploration the proposer chooses controls within the operator’s scope. Additional runs use the iteration’s controls.
3. Within those limits the executor uses the workflow’s evident intent, published node interfaces and connections to identify sources of randomness and choose which to vary. A count alone authorizes variation only in randomness. Varying a prompt, sampler, conditioning image or other non-random setting requires explicit direction.

Follow linked inputs to their sources and account for shared controls. When a requested variation conflicts with a fixed input, keep the setting fixed and explain the conflict and prevailing constraint. Record the settings used for each sample, including the node, input and values for variations and any known uncontrolled randomness.

**Acceptance.** Preserve composition and restoration while varying a custom detail node’s linked noise input. If the same source also drives locked restoration, leave it fixed and report why. In a separate experiment the operator can choose to vary composition instead.

**X3 · Contract · Sample count.** Report requested samples, realized samples and file count separately. Use the assigned starting index. Report the actual result even when it differs from the request. Explain a limitation such as a workflow with only one realization. An unfamiliar input name alone does not establish that limitation.

**X4 · Contract · Generate more.** An additional run continues the sequence where supported. Use the recorded workflow, inputs, controls and questions of the chosen iteration. Optimus appends the run and preserves the earlier runs, answers and summaries. It also summarizes the answers across runs.

**X5 · Essential · Run an earlier iteration.** The operator can generate more images for a recorded iteration while another workflow is current. The executor renders that iteration without a new edit or repair. Even a failed or stopped additional run leaves the iteration’s original outcome, assessment and branch selection intact.

**X6 · Contract · Run report.** The executor’s report is the record of what ran. The request supplies the requested count. The executor reports the realized count, each sample’s settings and files, and any failures with their cause and affected sample or output. The files produced at the assigned destination are the outputs. Name them relative to that directory. Optimus makes the local directory and editable workflow available to callers directly. Each execution attempt has its own output destination.

**X7 · Essential · Bounded work.** Optimus sets model-turn and time limits, including retries, execution and observation. Report the limit reached. When the operator stops work, Optimus stops commissioning work and retains the phase and available results.

## Observation

**B1 · Essential · Typed answers.** Answer each requested question once per applicable run, sample or output. Give a value of the requested type within the declared bounds or choices, or a reason the answer is unavailable. Zero, false and empty text are values. A question introduced later has no earlier answer.

**B2 · Essential · Measure only what was asked.** An empty question list still produces the run report and files. It calls for no measurements or judgments.

**B3 · Contract · Measured answers.** In both agent and hook execution, `observe` receives the execution request, the run report and the questions that can be measured. Use the report and the files it names to answer `run` questions such as realized count, sample settings, image dimensions or whether an image decodes. Answer from partial results too. For a readable image and a corrupt sibling, report the first width and explain why the second is unavailable. A measurement that cannot be taken affects only its own answer.

**B4 · Essential · Judgment.** The observer receives one image and its applicable `vlm` questions together. It returns typed judgments and may add commentary. For float ratings explicitly bounded from 0.00 to 1.00, use the anchors for absent, weak, partial, strong and full presence. If observation fails, retain the images and measured answers and explain which judgments are unavailable.

**B6 · Contract · Provenance.** Identify the subject, question, source, plugin revision and relevant settings for each answer, including the measurement used where applicable. Optimus computes the requested summaries and interprets results through its roles.

## Failures and outcomes

**F1 · Essential · Useful causes.** Report ComfyUI’s and the MCP server’s actual messages. Distinguish a rejected graph, a node failure, partial output and an unavailable service. Identify the failing node or sample when known. A display may shorten a message while keeping the full cause available.

**F2 · Contract · Keep useful results.** A directed change becomes current as soon as it produces any output. A poor result, failed sample or missing answer leaves the other results usable. If nothing is produced, the branch keeps its previous workflow and the accepted iteration retains the edit and cause. An exploration keeps its sequence separate until the operator applies a choice.

**F3 · Contract · Repair.** Give the builder actionable diagnostics, including the relevant node, value and error text. Optimus decides whether to commission a repair, another try or termination. A changed repair goes through Check again.

**F4 · Essential · Credentials.** Keep credentials out of project records, output descriptions and logs.

## Domain guidance

**D1 · Good judgment.** Give each role the ComfyUI knowledge useful for its assignment. Tailor context and feedback to the task.

- **D2 · Builder.** Explain API workflow conventions, a starting graph, project images and frozen inputs. Use installed node interfaces and model choices to make focused edits.
- **D3 · Proposer.** Explain interventions, model dependencies and sources of variation. Identify useful controls and questions for the comparison.
- **D4 · Evaluator.** Relate the actual edit to the prescription. Consider sample variation, missing answers and other possible explanations when drawing a lesson.
- **D5 · Skills.** Use Artokun’s skills for domain knowledge and supplement them with project conventions.
- **D6 · Executor.** Trace shared controls, preserve locked settings and report realized values, files and useful errors.

## Worked experiment

The operator asks for an exploration to bring out fabric texture while preserving composition. The proposer suggests a conditioning edit because it expects stronger detail and asks how visible the weave is. The builder inspects the installed node’s interface, edits the workflow and resolves any local objections.

The executor holds composition fixed and varies downstream noise. One sample saves a portrait and a mask. A second fails with ComfyUI’s message “Node 7 ran out of memory.” The report shows two requested samples, one realization and two files, along with both samples’ settings and the failure.

The plugin measures the width of each file. The observer can judge the weave in the portrait and explains why the mask cannot answer that question. The evaluator interprets the change with those limitations. Optimus records the lesson and the proposer uses it to choose the next intervention. The operator can inspect every try before choosing what to apply.

## Acceptance scenarios

| Operator action | Observable result |
|---|---|
| Request a prompt edit with four samples and no questions | The operator sees the edit, settings and files without a goal or target verdict. Only eligible randomness varies between draws. |
| Request four samples and receive five realizations | The report shows four requested and five realized, with the files of each sample. |
| Ask for width and lighthouse visibility | A readable image has a width and can answer false. A mask can have a width and an unavailable visibility answer. A measured zero remains zero. |
| Generate more from that iteration | The next run continues numbering where supported. Earlier answers stay intact and the combined summaries include the additional answers. |
| Change a frozen seed and reference a missing file | Check names both problems and gives corrections. |
| Submit with ComfyUI offline | The accepted change retains the service error and any edit. Without output the previous workflow stays current. |
| Stop after the first output of a directed change | The stopped iteration retains the output and becomes the basis for the next change. |
| Open an earlier workflow while exploring | The operator can edit the supplied copy without altering the recorded workflow or the branch’s current one. |
