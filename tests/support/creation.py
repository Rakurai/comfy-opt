"""A JSON creation request for the three-image workflow, and a project started the way Optimus
starts one: a Git repository whose only file is `clo/manifest.json`.

The request is plain JSON data written by hand, not built from the domain objects it describes, so
a request reader that misreads a field fails against it. The operations match those of
`tests/test_workflow_files.py` and the catalog is the hand-written one in
`tests/support/construction.py`, recorded into the request as JSON.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from tests.support.construction import NODES, image_catalog
from tests.support.targets import commit_all, git

ROLES = ("Composition", "Palette", "Texture")
IMAGES = {
    "Composition": "input/composition.png",
    "Palette": "input/palette.png",
    "Texture": "input/texture.png",
}
PIXELS = {role: f"{role} pixels".encode() for role in ROLES}
PURPOSES = {
    "Composition": "the scene to keep",
    "Palette": "the colours to borrow",
    "Texture": "the surface to add",
}
GRAIN_POWER = 0.1


def request(*, bound: bool = False) -> dict[str, Any]:
    """The creation request for the three-image workflow, with a binding for each role when
    `bound`. It is a fresh JSON document each call, so a test may change it freely."""
    catalog = image_catalog().node_catalog({n.class_type for n in NODES})
    document: dict[str, Any] = {
        "roles": list(ROLES),
        "operations": [
            {
                "name": "Match",
                "class_type": "ColorMatch",
                "connections": {"image_ref": "Palette", "image_target": "Composition"},
                "values": {"method": "reinhard"},
            },
            {
                "name": "Blend",
                "class_type": "ImageBlend",
                "connections": {"image1": "Match", "image2": "Texture"},
                "values": {"blend_factor": 0.15, "blend_mode": "soft_light"},
            },
            {
                "name": "Grain",
                "class_type": "LayerFilter: AddGrain",
                "connections": {"image": "Blend"},
                "values": {"grain_power": GRAIN_POWER},
            },
            {"name": "Result", "class_type": "SaveImage", "connections": {"images": "Grain"}},
        ],
        "catalog": catalog.model_dump(mode="json"),
    }
    if bound:
        document["bindings"] = [
            {"slot": role, "image": IMAGES[role], "purpose": PURPOSES[role]} for role in ROLES
        ]
    round_tripped: dict[str, Any] = json.loads(json.dumps(document))
    return round_tripped


def started_project(
    root: Path, manifest: Any = None, files: Mapping[str, bytes] | None = None
) -> Path:
    """A committed repository at `root` holding `manifest` (a literal minimal one by default) and
    `files`, as the project an operator or a driver starts from."""
    (root / "clo").mkdir(parents=True)
    text = (
        manifest.model_dump_json(indent=2)
        if manifest is not None
        else json.dumps({"id": "project", "name": "project", "platform": "comfy-opt"})
    )
    (root / "clo" / "manifest.json").write_text(text + "\n")
    for name, content in (files or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(content)
    git(root, "init", "--quiet")
    commit_all(root)
    return root


def create(checkout: Path, document: Mapping[str, Any]) -> tuple[str, ...]:
    """The objections to creating the workflow `document` asks for in `checkout`; none means the
    files were written. The operation is imported on the call so a missing one fails each test at
    its own call."""
    module = importlib.import_module("comfy_opt.creation")
    objections: Iterable[str] = module.create_workflow(checkout, document)
    return tuple(objections)


def changed_paths(checkout: Path) -> set[str]:
    """Every path the checkout changed or added since its last commit."""
    listing = git(checkout, "status", "--porcelain", "--untracked-files=all")
    return {line[3:] for line in listing.splitlines()}


def permitted_by(path: str, surface: Iterable[Any]) -> bool:
    """Whether a manifest's editable `surface` entries cover `path`: a file entry by equality and
    a directory entry for everything below it."""
    return any(
        PurePosixPath(path).is_relative_to(entry.path) if entry.directory else path == entry.path
        for entry in surface
    )
