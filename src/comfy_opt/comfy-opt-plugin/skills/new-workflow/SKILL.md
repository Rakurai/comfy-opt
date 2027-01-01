---
name: new-workflow
description: Build a workflow from scratch. Use when the task is "new" and there is no workflow.json.
---
1. Call start_from only with a starter or reference name listed in the assignment. It creates workflow.json and returns it. A gallery hit cannot be used until it has been prepared and appears in the assignment. Guide and gallery searches do not list starters. The adapter's own starters are txt2img, img2img, inpaint and upscale. Each is a single-checkpoint graph, and its checkpoint file, size, steps, CFG and sampler are replaceable defaults rather than choices. A family that loads its diffusion model, text encoder and VAE separately needs a prepared starter from the assignment. Adapt that one by replacing its prompt, size and file names, and keep its loaders. Without one, build that family from its guide instead of reshaping a checkpoint starter.
2. If workflow.json already holds direct edits from the operator, preserve them. Change only what the request needs.
3. Template filenames are examples. Confirm names with list_local_models (checkpoints for CheckpointLoaderSimple), or node_info(verbose=true) on the loader when its folder is not listed. Use the exact installed name. Respect a requested model or a reference workflow’s model and report missing resources. When the choice is open, use a compatible installed model.
4. Look up only facts the request, assignment and workflow leave unresolved. If the technique or model family is uncertain, call read_guide. If size, steps or CFG are missing from the request, load comfy-opt:change-model for the family defaults.
5. Load comfy-opt:image-inputs for photos and videos the workflow consumes. Media for inspection alone needs no binding.
6. Submit one patch with the model, prompts and settings, plus any media bindings in controls. Keep other template values.

Never write the whole workflow yourself.
