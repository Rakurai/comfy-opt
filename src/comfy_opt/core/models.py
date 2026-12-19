from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.workflow_format import ApiWorkflow

LOADERS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("CheckpointLoaderSimple", "ckpt_name", ("checkpoints",)),
    ("LoraLoader", "lora_name", ("loras",)),
    ("VAELoader", "vae_name", ("vae",)),
    ("UNETLoader", "unet_name", ("diffusion_models", "unet")),
    ("CLIPLoader", "clip_name", ("text_encoders", "clip")),
    ("ControlNetLoader", "control_net_name", ("controlnet",)),
    ("UpscaleModelLoader", "model_name", ("upscale_models",)),
)
"""The loader class, its model-file input and the ComfyUI model folders that input lists."""


class InstalledModels(BaseModel):
    """The model files ComfyUI reports installed, by model type.

    File names carry any subfolder, as ComfyUI's loaders list them. A type missing from
    `by_type` has no installed files.
    """

    model_config = ConfigDict(frozen=True)

    by_type: dict[str, tuple[str, ...]]

    def has(self, filename: str) -> bool:
        """Whether `filename` is installed under any model type, matched exactly."""
        return any(filename in files for files in self.by_type.values())


def loader_files(graph: ApiWorkflow) -> list[tuple[str, str, str, tuple[str, ...]]]:
    """`(node_id, input, file name, model folders)` for each common loader in `graph`."""
    return [
        (node_id, key, node["inputs"][key], folders)
        for node_id, node in graph.items()
        for class_type, key, folders in LOADERS
        if node.get("class_type") == class_type and isinstance(node["inputs"].get(key), str)
    ]
