---
name: change-model
description: Swap a checkpoint, diffusion model, LoRA, VAE or text encoder, or set sampler values that suit a model family.
---
## New template

Use the identified family’s ranges below to fill in omitted size, steps and CFG where the template sets them. Preserve explicit values.

## Existing workflow

A filename change alone is safe only within one model family.

Preserve the operator’s direct edits. Look up only facts still unresolved.

1. Use current resource evidence for inherited models. To confirm new or unknown names, use list_local_models on supported folders. For IP-Adapter or CLIP Vision use node_info(verbose=true) on the loader, such as IPAdapterModelLoader or CLIPVisionLoader. A partial or failed listing leaves availability unknown.
   If a required model is missing, name it in the summary. Preserve requested and inherited choices unless authorized to replace them.
2. Check the family against the operator’s requirements and loader. A filename alone cannot establish compatibility or trigger words. Use read_guide for unclear companion requirements. If the guide does not settle it either, say so in the summary.
3. Keep compatible wiring for a same-family swap. LoRAs, ControlNets and VAEs must match the family.
4. For a different family, also change the loader, encoder and latent nodes that the new model cannot run without. Check unfamiliar nodes with node_info.
5. Change size, steps or CFG only when requested. If the current settings do not suit the model, mention that in the summary.

## Family ranges

| Family | Loading | Size | Steps | CFG |
| --- | --- | --- | --- | --- |
| SD 1.5 | CheckpointLoaderSimple | 512 | 20-30 | 7-12 |
| SDXL, Illustrious | CheckpointLoaderSimple | 1024 | 20-40 | 5-10 |
| SDXL Turbo | CheckpointLoaderSimple | 512 | 1-4 | 1-2 |
| SDXL Lightning | checkpoint plus its matching LoRA | 1024 | 4-8 | 1-2 |

For a family not listed, rely on node_info and name the uncertainty in the summary. Preserve unrelated settings.
