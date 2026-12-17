# comfy-opt vocabulary

comfy-opt adapts ComfyUI workflows to Optimus. Optimus terms here refer to the dependency pinned by the package. Proposed terms describe designs under consideration.

## Experiments

**Optimus chain** — A linear sequence of iterations for one experiment.

**Iteration** — One optimization step, which may render many images.

**Outcome** — The disposition recorded for a committed iteration, distinct from a run's status.

**Surface configuration** — The workflow and parameter choices evaluated together in an iteration.

**Seed replica** — One execution of that configuration with a particular set of seed values.

**Seed input** — An integer workflow input the runner can vary between replicas.

**Chain seed** — The starting value for deterministic seed selection across a chain.

**Batch** — The replicas of a single configuration. Avoid population, generation and candidate for this distinction.

**Goal spec** — The user's description of the desired output and constraints.

**Task type** — The kind of goal being evaluated. The supported task is text to image.

**Goal axis** — A named quality the user wants assessed.

**Axis weights** — Relative importance assigned to goal axes.

**Results manifest** — The consumer's record of a standalone run's outputs and evaluation evidence.

**Run id** — The identity of one standalone evaluation, distinct from a chain or iteration.

**Output root** — The parent directory of standalone runs.

**Re-score** — Assess retained outputs under the current goal without rendering them again.

**Source run** — The earlier run whose rendered outputs a re-score uses.

**Status file** — The progress record a caller can poll for a standalone run.

**Reference binding** — The mapping from a declared input slot to a reference image.

**Experiment target** — The Git-managed workspace containing the workflow, goal and experiment configuration.

**Import finding** — A diagnostic reported while creating an experiment target.

## Adapter and roles

**PlatformAdapter** — Optimus's interface to a particular optimization domain.

**BasePlatformAdapter** — The Optimus base class providing default adapter behavior.

**CLISubprocessAdapter** — The Optimus adapter for separate runner and evaluator scripts.

**Plugin runner / Plugin evaluator** — The adapter stages that execute the workflow and measure its outputs, respectively.

**Agent evaluator** — An Optimus reasoning role that interprets results or faults.

**Success evaluator** — The agent evaluator for comparable output, even when quality is poor.

**Failure evaluator** — The agent evaluator for an iteration without comparable output.

**ProposerCheckObjection** — The Optimus representation for feedback to the proposer.

**ComfyObjection** — Proposed internal finding with ComfyUI-specific detail.

**Role** — A wrapped agent call including retry handling and any role check.

**Check** — A test of a role's response that can supply feedback for another attempt.

**Output check** — Evidence that a required element is present or a forbidden one absent. A missing judgment is distinct from a failed check.

**Feedback** — Information a role receives after its response fails a check.

**Proposer check** — Proposed review of an edit before execution.

**Downstream transform** — An operation on a successful role response after retries.

**Transient failure** — A service or transport problem that prevents a response.

**Output-shape failure** — A malformed response or one that fails its role check.

**Halt** — A chain-level stop without a new iteration commit.

**Burnout** — Exhaustion of response retries leading to an abandoned iteration.

**Setup brief** — Instructions produced by import to guide completion of the target.

**Repair loop** — A bounded attempt to correct a fault within the same iteration.

**Repair target** — The failure evaluator's choice between repair and revision.

**Result router** — The Optimus step selecting the evaluation path.

**`has_comparable_output`** — The adapter's signal that an iteration can be evaluated, independent of quality.

**Proposer check rules** — Proposed categories of mechanical objections to an edit.

**Proposer precheck** — Proposed deterministic inspection of workflow changes.

**Proposer critic** — Proposed advisory review of a workflow change by a model.

**Scaffold check** — A check that the experiment target and its environment are ready to run.

**ComfyUI graph-shape check** — The server's structural inspection of a graph. Use in the adapter is proposed.

**Tunable / Frozen** — A setting open to optimization or held fixed by policy.

## Evidence and trust

**Evaluator pipeline** — The stages that measure outputs and combine their evidence.

**Objective metrics** — Deterministic image measurements kept separate from the primary optimization metric.

**Evaluator identity** — The evaluator and version responsible for a judgment.

**Missing evidence** — A record of an unavailable observation and what it concerns.

**VisualAnalyst** — The replaceable image critic inside the plugin evaluator, distinct from an agent evaluator.

**Output-space constraint** — The restriction of analyst findings to observable qualities of the output.

**AxisFinding** — The analyst's score and rationale for one goal axis.

**Element detection** — The analyst's judgment of an element's presence, independent of whether the user wants it.

**Improvement pressure** — An observable direction for improvement without prescribing a workflow edit.

**Segment** — A proposed time window for scoring part of a video.

**Output transform** — A proposed redaction step for evaluator prose. Its safety as a release mechanism is unresolved.

**Surface compliance** — Compliance with file-level edit boundaries, distinct from key-level freeze discipline.

**Mechanical decomposition** — Separation of structural connections from surfaced values before applying tuning policy.

**Prior terminal** — The preceding iteration's final result supplied to the planner.

**Trusted** — Confidential material that frontier roles must never see. The partition alone gives no assurance for hosted operation.

**Trusted reference** — An editable handle standing in for a value held in the trusted sidecar.

**Endpoint-tier split** — Selection of a model endpoint by role identity.

**Trust audit log** — A content-free record of model calls, their endpoint tiers and outcomes.

**Debug capture** — Proposed opt-in retention of sensitive call content for troubleshooting.

**RoleRunner** — The call wrapper responsible for model access on behalf of a role.

**`typed_call`** — The pinned Optimus runtime's structured model-call primitive.

**EvaluationResult** — The plugin evaluator's response to Optimus.

**RunnerOutput** — The runner's execution record supplied to Optimus.

**Seed strategy** — The method used to choose the batch's seed values.

**Dedupe group** — Outputs with byte-identical artifacts across replicas.

## Workflows

**UI workflow** — The editable ComfyUI document including layout and presentation.

**API workflow** — The executable graph submitted to ComfyUI.

**Export** — Proposed reconstruction of an editable UI workflow from a selected iteration.

**Surface file** — A group of exposed workflow inputs for inspection and editing.

**Assembler** — The component combining the template, surface values and resolved trusted references for execution.

**Live ComfyUI** — A running ComfyUI instance accessible over HTTP.

**MCP server (artokun)** — The tool server through which the adapter accesses ComfyUI.

## Disambiguation rules

Call one step an iteration and the sequence a chain. Reserve run for execution and outcome for a committed disposition. Avoid trial, generation, individual and genome for optimization steps and configurations.

Use goal axis for the user-defined quality, objective metric for a measurement and primary metric for the optimization target. Re-scoring reuses retained artifacts. Calling it a rerun or replay can suggest new rendering.

Use role for the wrapped call and agent for the model inside it. Keep diagnostic details distinct from Optimus wire types. A trusted reference is a handle, never a propagated trust flag. Distinguish UI and API workflows whenever “graph” or “workflow file” is ambiguous.


Qualify “evaluator” as plugin, success or failure evaluator. Use “analyst” for image critique. Say “comparable” for output that can be scored, regardless of quality.

Always qualify “validate” and “validation” as scaffold check, manifest or policy schema parsing, proposer precheck, proposer critic or ComfyUI graph-shape check. The two proposed checks belong to the proposer design.
