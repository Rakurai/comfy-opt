"""What ComfyUI says about a proposed workflow, as objections, and the model files it has.

`catalog_objections` names each node whose class ComfyUI lacks, each input its class does not
declare, and each model-file input naming a file ComfyUI does not have, with installed names to
choose from. `model_lines` lists the installed files of the common core loaders for the builder's
guidance. Pure of optimus: the adapter opens the source and wraps the messages.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.scaffold_check import MODEL_FILE_INPUTS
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

LIST_LIMIT = 40
OBJECTION_NAMES = 12


class CatalogSource(Protocol):
    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog: ...

    def installed_models(self) -> InstalledModels: ...


def _installed(models: InstalledModels, folders: tuple[str, ...]) -> list[str]:
    return [name for folder in folders for name in models.by_type.get(folder, ())]


def model_lines(models: InstalledModels) -> list[str]:
    """`class.input: names` for each common loader with installed files, at most `LIST_LIMIT`."""
    lines = []
    for class_type, key, folders in LOADERS:
        names = _installed(models, folders)
        if names:
            lines.append(f"{class_type}.{key}: {', '.join(names[:LIST_LIMIT])}")
    return lines


def catalog_objections(graph: ApiWorkflow, source: CatalogSource) -> list[str]:
    """Every objection to `graph` from ComfyUI's node definitions and installed models."""
    classes = {n["class_type"] for n in graph.values() if isinstance(n.get("class_type"), str)}
    catalog = source.node_catalog(classes)
    models: InstalledModels | None = None
    found: list[str] = []
    for node_id, node in graph.items():
        class_type = node.get("class_type")
        spec = catalog.nodes.get(class_type) if isinstance(class_type, str) else None
        if spec is None:
            found.append(f"Node {node_id}: class {class_type} is not installed in ComfyUI.")
            continue
        declared = [i.name for i in spec.inputs]
        for key, value in node["inputs"].items():
            if key not in declared:
                found.append(
                    f"Node {node_id} ({class_type}) has no input {key}; "
                    f"its inputs are {', '.join(declared)}."
                )
            elif key in MODEL_FILE_INPUTS and isinstance(value, str):
                models = models if models is not None else source.installed_models()
                if not models.has(value):
                    found.append(_missing_model(node_id, key, value, models))
    return found


def _missing_model(node_id: str, key: str, value: str, models: InstalledModels) -> str:
    message = f"Node {node_id} input {key} names {value}, which ComfyUI lacks."
    folders = next((f for _, name, f in LOADERS if name == key), None)
    if folders is None:
        return message
    names = _installed(models, folders)
    return f"{message} Installed: {', '.join(names[:OBJECTION_NAMES]) or 'none'}."
