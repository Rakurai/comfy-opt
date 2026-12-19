"""The project images a workflow names: files in the checkout its image loaders read."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from comfy_opt.core.workflow_format import ApiWorkflow

IMAGE_LOADER_CLASSES = frozenset({"LoadImage", "LoadImageMask"})
PROJECT_IMAGE_DIR = "input"


@dataclass(frozen=True)
class ImageUpload:
    """One loader node whose `image` is a file of the project."""

    node_id: str
    image: str
    path: Path
    sha256: str


def _named_images(graph: ApiWorkflow) -> list[tuple[str, str]]:
    return [
        (node_id, node["inputs"]["image"])
        for node_id, node in graph.items()
        if node.get("class_type") in IMAGE_LOADER_CLASSES
        and isinstance(node["inputs"].get("image"), str)
    ]


def _project_file(project: Path, image: str) -> Path | None:
    """The regular file `image` names inside `project`, else none."""
    if PurePosixPath(image).is_absolute():
        return None
    path = (project / image).resolve()
    return path if path.is_relative_to(project.resolve()) and path.is_file() else None


def plan_uploads(project: Path, graph: ApiWorkflow) -> tuple[ImageUpload, ...]:
    """An upload for each image loader whose `image` is a regular file inside `project`; any
    other value is left to ComfyUI."""
    plans: list[ImageUpload] = []
    for node_id, image in _named_images(graph):
        path = _project_file(project, image)
        if path is not None:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            plans.append(ImageUpload(node_id, image, path, digest))
    return tuple(plans)


def missing_project_images(project: Path, graph: ApiWorkflow) -> tuple[str, ...]:
    """Node IDs of image loaders that name a path under `input/` that is no file of `project`."""
    return tuple(
        node_id
        for node_id, image in _named_images(graph)
        if PurePosixPath(image).parts[:1] == (PROJECT_IMAGE_DIR,)
        and len(PurePosixPath(image).parts) > 1
        and _project_file(project, image) is None
    )
