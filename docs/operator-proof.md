# Operator guide: from an empty directory to a second change

> This document describes retired code: the baseline adapter was removed from the repository, and a later documents feature rewrites it.

This describes the current adapter. The agent-driven design in the product requirements is pending implementation.

This page takes an operator from an empty directory to a first image and a second change, with the commands to run. Run them from a shell with `clo` and `comfy-opt` installed (`make setup` in the comfy-opt checkout). It needs a ComfyUI you start yourself with a checkpoint installed. Calls to a model cost money, so the optimizer call and the analyst call each need your decision to make them.

## Environment

```
export COMFYUI_URL=http://localhost:8188          # the default when unset
export ANTHROPIC_API_KEY=...                       # the optimizer; the variable named by optimizer.api_key_env in the policy
export COMFY_OPT_ANALYST_API_KEY=...               # the visual analyst; omit it to keep images unscored
```

## Settings kept outside the project

Keep `goal.yaml` and `policy.yaml` outside the repository: a started project must stay clean, and each try commits the copies you supply.

```
mkdir lighthouse-settings lighthouse
```

`lighthouse-settings/goal.yaml`:

```yaml
task_type: text_to_image
axes:
  - name: atmosphere
    description: The image feels like dusk, with low warm light against a darkening sky.
    weight: 2
  - name: composition
    description: One lighthouse is the clear subject, placed off center.
    weight: 1
required_elements:
  - name: lighthouse
forbidden_elements:
  - name: text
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
  analyst:
    base_url: http://localhost:1234/v1
    model: my-vision-model
```

Leave `analyst` out, or leave the key unset, and every try keeps its images without a score. `tuning.frozen` under `platform_policy` takes `{node_id, key}` entries the builder must not change.

## The first image

```
cd lighthouse
clo start --platform comfy-opt --project lighthouse
clo optimize --branch main \
  --instruction "A text-to-image workflow: a lighthouse at dusk, painterly" \
  --file goal.yaml=../lighthouse-settings/goal.yaml \
  --file clo/policy.yaml=../lighthouse-settings/policy.yaml
```

`clo start` commits only `clo/manifest.json`. The builder writes `workflow.json`. Check lists the installed checkpoints when it guessed a name wrong, and the builder corrects it before anything renders. The commit holds the workflow, the goal and policy copies, and the score when an analyst ran. The images stay under `clo/output/` and are never committed.

To start from a workflow you already have, convert its UI export once and supply the result with the request:

```
comfy-opt import ~/exports/my-workflow.json --output ../lighthouse-settings/workflow.json
clo optimize --branch main --instruction "Make it a lighthouse at dusk" \
  --file workflow.json=../lighthouse-settings/workflow.json \
  --file goal.yaml=../lighthouse-settings/goal.yaml \
  --file clo/policy.yaml=../lighthouse-settings/policy.yaml
```

A file in the request such as `--file input/photo.png=$HOME/pictures/photo.png` becomes a project image the workflow can name.

## Read the result

```
clo history --branch main
clo show <sha>
```

`clo show` prints the try's metrics, constraints and `Evidence:` path. Open that attempt directory to see the images and `manifest.json`, which records each image's `sha256`, its seed and its scores. A try without a goal or analyst is committed unscored and still has its images.

## The second change

```
clo optimize --branch main --instruction "Make the sky stormier, keep the lighthouse" \
  --file goal.yaml=../lighthouse-settings/goal.yaml \
  --file clo/policy.yaml=../lighthouse-settings/policy.yaml
```

The workflow's seeds are the seeds used, so this renders the same seeds as the first try and the difference comes from the edit. To get a different image from the same workflow, ask for it: `--instruction "Same workflow, a different seed"` edits the seed and the commit records it.

An experiment chains tries under the policy's stop conditions. Each try is shown the previous scores and the judge's notes on the images. Run it on a branch of its own and begin by scoring the workflow as it is:

```
git branch try/stormier main
clo optimize --branch try/stormier --experiment --instruction "Render the workflow unchanged." \
  --file goal.yaml=../lighthouse-settings/goal.yaml \
  --file clo/policy.yaml=../lighthouse-settings/policy.yaml
```

`clo integrate --branch try/stormier --into main --message "Stormier sky"` then adds the finished branch to `main` as one commit and deletes the branch.

## When something is wrong

- `clo` exits 1 before starting: read the refusal code. A dirty checkout (`DIRTY_CHECKOUT`) means a file in the project is uncommitted.
- ComfyUI unreachable: the run halts with no repair turn. Start it, or set `COMFYUI_URL`.
- `clo scaffold-check` probes ComfyUI and reports unreachable servers, unknown workflow files and missing model files; it makes no model call.
- An unscored try with images means no goal, no analyst endpoint, no key, or an analyst that failed on every image. The manifest's `analyst_skipped` says which.
