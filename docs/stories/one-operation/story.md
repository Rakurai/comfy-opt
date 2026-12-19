# One operation

## Outcome

An operator can start an empty directory, describe a workflow in words and see its first image, then ask for a second change and see how it differs. Creating, editing, supplying an image and rendering again are one operation, and the project holds one workflow file.

## Behavior

- **Start.** `clo start --platform comfy-opt` commits only the manifest the adapter supplies, with no ComfyUI contact. The project needs no manifest edit afterward.
- **Request.** `clo optimize --branch main --instruction ... --file ...` makes one try. The builder creates or edits `workflow.json`, in ComfyUI API format. The request may supply the operator's own workflow, a goal, a policy and project images.
- **Seeds.** The seed in the workflow is the seed used. A changed prompt renders with the same seeds, a repeated request reproduces the same images, and another image is an edit of the seed, recorded in the commit.
- **Guidance and Check.** The builder is told which model files ComfyUI lists for common loaders. Before rendering, Check objects to a frozen input changed, a project image that does not exist, a UI-format workflow, and a class, input or model file ComfyUI lacks, naming what is installed.
- **Scoring.** With a goal, an analyst endpoint in the policy and `COMFY_OPT_ANALYST_API_KEY`, each try is scored and the next try in an experiment is shown the per-image notes. Without any of them the try is committed unscored with its images.
- **Import.** `comfy-opt import UI.json --output FILE` writes one API-format file and nothing else. It refuses an existing FILE.

## Acceptance criteria

- `clo start` followed by a request creates `workflow.json`, renders it and commits the file with the output reference and score. No file other than the manifest exists before the request.
- A request that changes only a prompt renders with the seeds of the commit before it. An edited seed changes them. A repair inside one request keeps its seeds.
- Replica 1 submits the stored values. A frozen input the builder changes is an objection naming the node and key.
- A supplied API-format workflow is the starting point of the request. A UI-format `workflow.json` is refused with the import command named.
- A project image named by a loader is uploaded once and recorded. A named image that is no file is an objection.
- With ComfyUI reachable, an uninstalled class or model file is an objection that lists what is installed; unreachable, those objections are skipped.
- An experiment's next try opens with feedback holding each image's blend, its weak axes with notes and the failed elements, within 3,000 characters.
- A request with no goal, no analyst or an analyst that fails on every image commits its images unscored.
- `comfy-opt import` writes one file, creates no repository and refuses an existing output path.

## Scope boundaries

Image workflows only. Exporting a result back to a UI workflow, video, and old project layouts are out of scope. Optimus owns history, budgets and integration.

## Open questions

None.
