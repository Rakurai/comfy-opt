---
name: image-inputs
description: Use supplied images in a workflow, for example as an img2img source, a mask, or a pose or style reference.
---
Supplied images have names such as "pose". Use the name, never a file path.

1. Add or find a LoadImage node for each image.
2. Bind it in the same submission through controls, using the loader's node ID as the key:
   "controls":{"images":{"2":"pose"}}
3. Two different images need two loaders, even when their filenames match.

To replace a photo, bind its existing loader to the new name.

The file is uploaded when the workflow runs, so the loader's own image value can be any placeholder, such as "input.png".
LoadImage outputs: 0 is the image, 1 is the mask.
For img2img, encode the image with VAEEncode, use it as the sampler's latent_image, and set denoise between 0.4 and 0.8. At 1.0 the source image has no effect.
