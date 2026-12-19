"""What ComfyUI says about a proposed workflow, as objections, and the model files it has.

`catalog_objections` names each node whose class ComfyUI lacks and each common loader naming a
model file ComfyUI does not have, with installed names to choose from. Input names are left to
ComfyUI: a class can accept inputs its definition does not list. `model_lines` lists the installed
files of the common core loaders for the builder's guidance. Pure of optimus: the adapter opens
the source and wraps the messages.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from typing import Protocol

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import LOADERS, InstalledModels, loader_files
from comfy_opt.core.workflow_format import ApiWorkflow

_LOG = logging.getLogger(__name__)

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
    """Every objection to `graph` from ComfyUI's node definitions and installed models. A model
    listing ComfyUI cannot give in full draws no model-file objection."""
    classes = {n["class_type"] for n in graph.values() if isinstance(n.get("class_type"), str)}
    catalog = source.node_catalog(classes)
    found = [
        f"Node {node_id}: class {node.get('class_type')} is not installed in ComfyUI."
        for node_id, node in graph.items()
        if str(node.get("class_type")) not in catalog.nodes
    ]
    named = loader_files(graph)
    if not named:
        return found
    try:
        models = source.installed_models()
    except ComfyOptError as error:
        _LOG.warning("model-file objections skipped (%s)", error.code)
        return found
    for node_id, key, value, folders in named:
        if not models.has(value):
            names = ", ".join(_installed(models, folders)[:OBJECTION_NAMES]) or "none"
            found.append(
                f"Node {node_id} input {key} names {value}, which ComfyUI lacks. "
                f"Installed: {names}."
            )
    return found
