---
name: image-inputs
description: Use supplied images in a workflow, for example as an img2img source, a mask, or a pose or style reference.
---
Supplied images have names such as "pose". Use the name, never a file path.

A photo for inspection alone needs no loader or binding. For each image the workflow consumes, find or add a LoadImage node and bind its node ID to the supplied name in controls. Two different inputs need two loaders even when their filenames match.

To replace a photo, bind its existing loader to the new name. Change only the binding. Keep the loader and its placeholder unchanged.

Example replacement for loader 12
{"controls":{"images":{"12":"sky"}},"summary":"Use sky as the input photo."}

The file is uploaded when the workflow runs, so the loader's own image value can be any placeholder, such as "input.png".
LoadImage outputs: 0 is the image, 1 is the mask.
For img2img, encode the image with VAEEncode, use it as the sampler's latent_image, and set denoise between 0.4 and 0.8. At 1.0 the source image has no effect.
