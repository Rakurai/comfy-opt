---
name: new-workflow
description: Build a workflow from scratch. Use when the task is "new" and there is no workflow.json.
---
1. Call start_from with the closest template: txt2img, img2img, inpaint or upscale. It creates workflow.json and returns it.
2. Template filenames are examples. Check the loader’s folder with list_local_models (checkpoints for CheckpointLoaderSimple). Use the exact installed name. Respect a requested model or a reference workflow’s model and report missing resources. When the choice is open, use a compatible installed model.
3. If size, steps or CFG are missing from the request, load comfy-opt:change-model for the family defaults.
4. Load comfy-opt:image-inputs for photos the workflow consumes. Photos for inspection alone need no binding.
5. Submit one patch with the model, prompts and settings, plus any image bindings in controls. Keep other template values.

Never write the whole workflow yourself.
