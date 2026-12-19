"""Hand-written node catalogs for the text-to-image node types.

The input order mirrors the order ComfyUI's UI lays widgets out (the order of
`widgets_values`), written from the saved workflow in `fixtures/t2i_ui.json`, not derived by
running any code under test.
"""

from __future__ import annotations

from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec


def link(name: str) -> InputSpec:
    return InputSpec(name=name, kind="link")


def widget(name: str, *, control_after_generate: bool = False) -> InputSpec:
    return InputSpec(name=name, kind="widget", control_after_generate=control_after_generate)


def node_spec(class_type: str, *inputs: InputSpec) -> NodeSpec:
    return NodeSpec(class_type=class_type, inputs=inputs)


def catalog(*specs: NodeSpec) -> NodeCatalog:
    return NodeCatalog(nodes={s.class_type: s for s in specs})


CHECKPOINT = node_spec("CheckpointLoaderSimple", widget("ckpt_name"))
CLIP_TEXT = node_spec("CLIPTextEncode", link("clip"), widget("text"))
EMPTY_LATENT = node_spec(
    "EmptyLatentImage", widget("width"), widget("height"), widget("batch_size")
)
KSAMPLER = node_spec(
    "KSampler",
    link("model"),
    link("positive"),
    link("negative"),
    link("latent_image"),
    widget("seed", control_after_generate=True),
    widget("steps"),
    widget("cfg"),
    widget("sampler_name"),
    widget("scheduler"),
    widget("denoise"),
)
VAE_DECODE = node_spec("VAEDecode", link("samples"), link("vae"))
SAVE_IMAGE = node_spec("SaveImage", link("images"), widget("filename_prefix"))
LOAD_IMAGE = node_spec("LoadImage", widget("image"))
LATENT_UPSCALE = node_spec(
    "LatentUpscaleBy", link("samples"), widget("upscale_method"), widget("scale_by")
)


def t2i_catalog() -> NodeCatalog:
    return catalog(
        CHECKPOINT, CLIP_TEXT, EMPTY_LATENT, KSAMPLER, VAE_DECODE, SAVE_IMAGE, LOAD_IMAGE
    )
