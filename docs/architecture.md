# Architecture

> This document describes retired code: the baseline adapter was removed from the repository, and a later documents feature rewrites it.

This describes the adapter as built. The product requirements describe the intended agent-driven replacement.

## Relationship to optimus

comfy-opt is an optimus `PlatformAdapter` registered as platform `comfy-opt` through the `clo.platforms` entry point. The adapter is the only module that imports optimus; the workflow primitives it wires together live in `core/`, free of optimus imports and of ComfyUI transport, a testability boundary rather than a product surface. Optimus is a pinned git dependency, and the pin defines the contract comfy-opt targets.

Optimus owns the loop: the builder conversation, the policy snapshot, allowed edits, budget, repair, Git history and commits. comfy-opt owns what sits behind the adapter hooks and adds no lifecycle concept that competes with optimus's. Optimus's `EvaluationResult` is the wire contract and is never redefined: metrics, constraints, an evidence reference and `feedback` carry what optimus records and shows the next try; `details` and the files in the attempt's directory carry the rest.

The adapter supplies:

- `bootstrap`: the starting manifest for `clo start`, built in memory. It writes nothing and contacts no ComfyUI. The manifest declares `COMFYUI_URL`, `COMFY_OPT_RUN_ID` and, optional for the evaluator, `COMFY_OPT_ANALYST_API_KEY`.
- `prompt_fragment`: builder guidance, with the model files ComfyUI lists for the common core loaders. Without ComfyUI the list is left out.
- `check`: objections to a proposal before it renders.
- `run`, `has_comparable_output`, `evaluate` and the failure description. `run` claims the leaf optimus assigns and renders; `evaluate` scores it and returns metrics, constraints, evidence reference and `feedback`.
- `scaffold_check`, which optimus runs only under `clo scaffold-check`, never at the start of a run.

## One workflow file

The project holds one workflow, `workflow.json`, in ComfyUI API format. It is the manifest's only surface; the builder may create and edit it. The operator supplies `goal.yaml` and `clo/policy.yaml` with `--file`, so each try commits them and the builder cannot edit them. Project images live under `input/` and arrive the same way. The runner submits the file as written.

## Settings

`platform_policy` in `clo/policy.yaml` holds what the operator decides per run: the frozen inputs, the seed replica count and the analyst endpoint. `platform_config` in the manifest holds only process settings: the output root, timeouts and the bimodality threshold. Both reject unknown keys. The ComfyUI address is `COMFYUI_URL` or `http://localhost:8188`, everywhere. The analyst key is `COMFY_OPT_ANALYST_API_KEY` and is never written to a file. Optimus hands each recipient only the variables the manifest declares, so the optimizer's credential reaches neither the analyst, ComfyUI nor the MCP server.

A started project therefore needs no manifest edit. It scores once the operator supplies a goal, an analyst endpoint and the key.

## Check

`check` runs before each render and returns every objection in one round. An objection names the node and key and never a value, except that the ComfyUI objections name the class or model file to correct:

- a frozen input changed from the parent. When the parent has no `workflow.json` the comparison is skipped.
- a project image path under `input/` that is no file.
- a UI-format `workflow.json`, with the instruction to run `comfy-opt import`, or a `workflow.json` that cannot be read.
- with ComfyUI reachable: a `class_type` not installed, and a common loader naming a model file that is not installed, with some of the installed names. With ComfyUI unreachable these objections are skipped with a warning, and the run halts as a platform failure.

Optimus runs an unchanged tree without calling Check.

## Entry surfaces

Chain operations (`start`, `optimize`, `history`, `show`, `integrate`, `evaluate`, `scaffold-check`) belong to `clo`. The `comfy-opt` CLI has one command, `import UI.json --output FILE`, which converts a UI-format export to the API-format file a project holds. It writes that file and nothing else, refuses an existing FILE and needs a reachable ComfyUI for the node catalog. The operator's export reaches a project as `clo optimize --file workflow.json=FILE` in the request that gives the instruction.

Every `comfy-opt` command prints a typed result as JSON on stdout, or on failure a `{code, message, details}` error as JSON on stderr with a non-zero exit. Error codes are additive-only. The run directory layout is a documented interface with a layout version marker and is additive-only.

## Execution structure

**Runner and evaluator.** The plugin runner (`comfy_opt.runner`) submits to ComfyUI, polls, collects and decode-probes outputs, and emits raw evidence without interpretation. The plugin evaluator (`comfy_opt.evaluator`) scores it. Both are adapter modules, not scripts in the project. Neither imports optimus; the adapter wraps their results. Structured payloads travel as JSON strings in optimus's string-valued artifact bag.

**ComfyUI facade.** `comfy_client` is the only code that names the `comfyui-mcp` server's tools, actions, pinned version or output shapes, and the only owner of an event loop; its interface is synchronous. Agents never reach the MCP server. The server it launches is restricted to the tools and actions the facade names.

**Visual analyst.** A stage of the evaluator, not an optimus role. It uses its own synchronous HTTP client outside `core/` and its own retry rules. Its instructions ship as `comfy_opt/skills/system/visual-analyst.md` and ask for observable-image prose only.

## Failure handling

A fault is recorded by phase on the run's evidence and `has_comparable_output` keys on it. A run with no comparable output takes optimus's failure route: `clo evaluate` fails, a try is repaired within the policy's cap. An unreachable ComfyUI is a platform failure with a fixed message and halts. The analyst is the exception to stopping: a failed call becomes missing evidence on that group and the run continues. When the analyst judged no image, or the goal is malformed, the evaluator fails and optimus commits the try unscored with its images.

## Storage

Run directories live under the output root, `clo/output` by default, which a started repository excludes, so the next change finds a clean checkout. Optimus's traces belong to optimus. Git history carries optimus's commits and each result's evidence reference, which resolves to the attempt directory whose manifest records each image's digest.

## Deployment requirements

- A running ComfyUI, started by the operator, at `COMFYUI_URL`.
- The pinned `comfyui-mcp` server, which the facade launches with `npx`, so Node must be available.
- For scoring, a vision-capable OpenAI-compatible chat endpoint that honors a JSON-schema response format.
- Python and the pinned optimus, installed with `make setup`.
- Tests fake ComfyUI behind the facade and the analyst endpoint behind its HTTP client and never call real models.
