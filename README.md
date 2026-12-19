# comfy-opt

comfy-opt gives [Optimus](https://github.com/Rakurai/optimus) (`clo`) the ComfyUI knowledge to create, change and measure image workflows. You describe a change in words. A builder edits one `workflow.json`, ComfyUI renders it, and a visual analyst can score the images against your goal. Each try is a Git commit that holds the edit and its evidence.

## Requirements

- Python 3.12 or 3.13, and [uv](https://docs.astral.sh/uv/).
- Node, because comfy-opt launches the `comfyui-mcp` server with `npx`.
- A ComfyUI that you start yourself, with a checkpoint installed. Set `COMFYUI_URL` if it is not at `http://localhost:8188`.
- An API key for the builder's model. Scoring is optional and needs a vision-capable OpenAI-compatible endpoint and `COMFY_OPT_ANALYST_API_KEY`.

Model calls cost money, so the builder call and the analyst call are yours to start.

## Install

```
make setup
```

This installs the project with its pinned Optimus and the pre-commit hook.

## Quickstart

In an empty directory, start a project and ask for a first workflow in words. No other file is needed.

```
clo start --platform comfy-opt --project lighthouse
clo optimize --branch main --instruction "A text-to-image workflow: a lighthouse at dusk, painterly"
clo history --branch main
```

To start from a workflow you already have, `comfy-opt import` converts a UI export to API format. It is optional.

```
comfy-opt import my-workflow.json --output workflow.json
```

Supply the result, a goal and a policy with `--file` on the request. The operator guide covers goals, scoring, the second change and experiments.

## Where to read next

- [`docs/operator-proof.md`](docs/operator-proof.md): the walkthrough from an empty directory to a second change.
- [`docs/intent.md`](docs/intent.md): what comfy-opt is for and its boundaries.
- [`docs/architecture.md`](docs/architecture.md) and [`docs/model.md`](docs/model.md): how it is built, and the meaning of seeds, run evidence and scoring.
- [`CONTEXT.md`](CONTEXT.md): the project's vocabulary.
- [`AGENTS.md`](AGENTS.md): guidance for agents working in this repository.
