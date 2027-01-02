---
name: image-inputs
description: Bind supplied images or videos in a workflow, for example as an img2img source, a mask, or a pose or style reference.
---
A photo for inspection alone needs no loader or binding. For each image the workflow consumes, find or add a LoadImage node and map its node ID in `controls.images` to the exact key in Build inputs. For example, for `{"sky":"clouds.png"}` bind the key `sky`. For a video, use LoadVideo the same way. Keep managed LoadImage and LoadVideo nodes and preserve the operator’s direct edits. Different inputs need different loaders even when their filenames match.

Trace loader outputs to the consuming fields to distinguish roles such as style and composition. A supplied name without a binding does not feed a loader. For a bound loader, the effective file replaces the graph placeholder at execution.

To replace a photo, bind its existing loader to the new name. Change only the binding. Keep the loader and its placeholder unchanged.

Example replacement for loader 12
{"controls":{"images":{"12":"sky"}},"summary":"Use sky as the input photo."}

Only a bound loader can use a placeholder such as "input.png". The adapter supplies the exact shared filename at execution. Ask for an explicit import if a needed photo is outside project inputs and outputs. Use SaveImage with a literal filename prefix for managed still results. For a movie, connect a VIDEO output such as CreateVideo to SaveVideo with a literal filename prefix, and set format to mp4, format.codec to h264 and optional format.codec.encoding to auto. A movie workflow needs no still saver. Call node_info with selection {"format":"mp4","format.codec":"h264"} for that branch.
LoadImage output 0 is RGB. Output 1 is inverse alpha for an RGBA file (opaque 0, transparent 1). Without alpha the mask is empty.

Choose the path to SaveImage according to the request.

- For unchanged opaque pixels, composite after decoding. ImageCompositeMasked takes destination at mask 0 and source at mask 1. With the original inverse alpha, use the original as destination and generated image as source. Match dimensions and alignment. For example, with LoadImage 12 and VAEDecode 9, send this node’s output 0 to SaveImage.

```json
{"class_type":"ImageCompositeMasked","inputs":{"destination":["12",0],"source":["9",0],"mask":["12",1],"x":0,"y":0,"resize_source":false}}
```

- For an img2img repaint, connect VAEEncode to the sampler's latent_image. A typical denoise is 0.4 to 0.8. At full denoise the source latent can lose its influence.

Trace the links back from SaveImage or SaveVideo. A connected path alone cannot establish visual fidelity.
