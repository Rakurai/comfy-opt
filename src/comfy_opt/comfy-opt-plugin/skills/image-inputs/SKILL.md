---
name: image-inputs
description: Use supplied images in a workflow, for example as an img2img source, a mask, or a pose or style reference.
---
A photo for inspection alone needs no loader or binding. For each image the workflow consumes, find or add a LoadImage node and bind its node ID in controls to an exact name from “Supplied input names”. Different inputs need different loaders even when their filenames match.

To replace a photo, bind its existing loader to the new name. Change only the binding. Keep the loader and its placeholder unchanged.

Example replacement for loader 12
{"controls":{"images":{"12":"sky"}},"summary":"Use sky as the input photo."}

Only a bound loader can use a placeholder such as "input.png". The file is uploaded when the workflow runs.
LoadImage outputs: 0 is the image, 1 is the mask.

Choose the path to SaveImage according to the request.

- For unchanged pixels, route those pixels directly to the output, for example by compositing the original over a new background. Generative reconstruction can change them.
- For an img2img repaint, connect VAEEncode to the sampler's latent_image. A typical denoise is 0.4 to 0.8. At full denoise the source latent can lose its influence.

Trace the links back from SaveImage. A connected path alone cannot establish visual fidelity.
