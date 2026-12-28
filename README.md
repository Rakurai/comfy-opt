# comfy-opt

> This document describes retired code: the baseline adapter was removed from the repository, and a later documents feature rewrites it.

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

Keep the policy outside the project. A started project must stay clean, and each try commits the copies you supply.

```
mkdir lighthouse-settings lighthouse
```

`lighthouse-settings/policy.yaml`:

```yaml
objective:
  primary_metric: weighted_blend
  direction: maximize
stop_conditions:
  max_iterations: 3
  max_abandoned_iterations: 2
  check_retry_cap: 2
  repair_attempts_cap: 2
platform_policy:
  seed_replicas: 2
```

Start the project in its directory and ask for a first workflow in words. Without a goal and an analyst, each image is kept without a score.

```
cd lighthouse
clo start --platform comfy-opt --project lighthouse
clo optimize --branch main \
  --instruction "A text-to-image workflow: a lighthouse at dusk, painterly" \
  --file clo/policy.yaml=../lighthouse-settings/policy.yaml
clo history --branch main
```

To start from a workflow you already have, `comfy-opt import` converts a UI export to API format. It is optional. Write the result outside the project, because a started project must stay clean.

```
comfy-opt import my-workflow.json --output ../lighthouse-settings/workflow.json
```

Supply it with `--file workflow.json=../lighthouse-settings/workflow.json` on the request. The operator guide covers goals, scoring, the second change and experiments.

## Where to read next

- [`docs/operator-proof.md`](docs/operator-proof.md): the walkthrough from an empty directory to a second change.
- [`docs/PRD.md`](docs/PRD.md): what comfy-opt is for, its requirements and its contracts with Optimus.
- [`docs/architecture.md`](docs/architecture.md) and [`docs/model.md`](docs/model.md): how it is built, and the meaning of seeds, run evidence and scoring.
- [`CONTEXT.md`](CONTEXT.md): the project's vocabulary.
- [`AGENTS.md`](AGENTS.md): guidance for agents working in this repository.
