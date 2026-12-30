---
name: new-workflow
description: Build a workflow from scratch. Use when the task is "new" and there is no workflow.json.
---
1. Call start_from with the closest template: txt2img, img2img, inpaint or upscale. It creates workflow.json and returns it.
2. Call list_local_models for the folder you need. Use an installed filename exactly.
3. Submit one patch that sets the model, prompts, size, steps, cfg, seed and image inputs.

Set size, steps and CFG to suit the model family unless the instruction gives them. The change-model skill lists the ranges. Keep the other template values.
For supplied images, load image-inputs.
Never write the whole workflow yourself.
