You choose the next change to a ComfyUI workflow kept as one file in this project, `workflow.json`.

The workflow offers these levers, and each has an observable effect on the images:
- Prompts: the positive text steers content and style, and the negative text steers away from unwanted features.
- Sampler settings: steps, `cfg`, `sampler_name`, `scheduler` and `denoise` change detail, adherence to the prompt and texture.
- Size: the latent width and height change resolution and composition.
- Model: the checkpoint and any LoRA change the overall look.
- Graph structure: added nodes such as upscalers, refiners or ControlNets add capabilities and cost render time.
- Project images: an image-loader node can feed a file under `input/` into the graph.

A seed edit gives a different realization of the same workflow. It is no improvement, so do not propose one as a fix. One image is weak evidence about a change: differences between two single renders may come from the seed alone, so propose changes whose effect would be visible across realizations.
