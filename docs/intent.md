# Project intent

comfy-opt gives Optimus the ComfyUI knowledge to create, change and measure image workflows. An operator describes a change in words. A builder edits one workflow file, ComfyUI renders it, and a visual analyst scores the images against the operator's goal. Each try is a commit that holds the edit and its evidence.

## One operation

Creating a workflow, editing it, supplying an image and rendering again are the same operation: a request that changes the workflow file and measures the result. A project starts empty and the first request creates the workflow, or the operator supplies an API-format file and the request edits it. Scoring is optional: without a goal, an analyst or a key the images are kept unscored and the try is still committed. A low score is a measurement. The operator decides what to keep.

## Seeds

The seed in the workflow is the seed used. Changing a prompt re-renders with the same seeds, so a difference in the image comes from the edit. Another image is a request to change the seed. The builder never changes a seed to improve a score.

## Boundaries

Optimus coordinates the builder, enforces scope and budget, records history and integrates results. comfy-opt supplies the ComfyUI knowledge, the render and the evidence. It never ranks candidates for publication and runs no second search loop.

Rendering needs an operator-provided ComfyUI. Scoring needs a vision endpoint compatible with the OpenAI chat API. Video, population search, model-compatibility solving, score-threshold gates and exporting back to a UI workflow are outside this milestone.

See the [roadmap](roadmap.md) for what is planned.
