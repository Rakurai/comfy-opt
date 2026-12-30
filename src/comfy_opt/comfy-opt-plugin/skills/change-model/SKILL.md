---
name: change-model
description: Swap a checkpoint, diffusion model, LoRA, VAE or text encoder, or set sampler values that suit a model family.
---
A filename change alone is safe only within one model family.

1. Find the installed filename with list_local_models. If the requested model is missing, keep the requested name and say so in the summary. Never substitute another.
2. Identify the family from the filename or the operator's words. If neither settles it, say so in the summary.
3. Same family: replace the filename only. LoRAs, ControlNets and VAEs must match the family.
4. Different family: also change the loader, encoder and latent nodes that the new model cannot run without. Check unfamiliar nodes with node_info.
5. The ranges below are advice, not permission. Change size, steps or CFG only if the instruction asks for suitable settings. Otherwise leave them and name the mismatch in the summary.

| Family | Loading | Size | Steps | CFG |
| --- | --- | --- | --- | --- |
| SD 1.5 | CheckpointLoaderSimple | 512 | 20-30 | 7-12 |
| SDXL, Illustrious | CheckpointLoaderSimple | 1024 | 20-40 | 5-10 |
| SDXL Turbo | CheckpointLoaderSimple | 512 | 1-4 | 1-2 |
| SDXL Lightning | checkpoint plus its matching LoRA | 1024 | 4-8 | 1-2 |

For a family not listed, rely on node_info and name the uncertainty in the summary. Leave prompts, seeds and everything else unchanged.
