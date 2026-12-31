---
name: new-workflow
description: Build a workflow from scratch. Use when the task is "new" and there is no workflow.json.
---
1. Call start_from with the closest template: txt2img, img2img, inpaint or upscale. It creates workflow.json and returns it.
2. Call list_local_models for the folder you need. Template filenames are examples. For a free choice use an installed filename exactly. Keep any specifically requested model and report if unavailable.
3. If size, steps or CFG are missing from the request, load comfy-opt:change-model for the family defaults.
4. Load comfy-opt:image-inputs for photos the workflow consumes. Photos for inspection alone need no binding.
5. Submit one patch with the model, prompts and settings, plus any image bindings in controls. Keep other template values.

Never write the whole workflow yourself.
