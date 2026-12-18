"""A stored version built from files, and the call into the workflow-file writer.

The base version is written by hand, not by the writer under test: its template holds values that
differ from what it assembles to, because a surface file overrides some and a pin holds another.
That is how a stored version looks after tuning, and it is what a structural write must not flatten.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

from comfy_opt.core.bindings import Bindings
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.policy import load_freezes
from tests.support.checks import write_bindings, write_goal, write_workflow_inputs, write_yaml
from tests.support.construction import NODES, image_catalog
from tests.support.targets import commit_all, git

COMPOSITION, PALETTE, TEXTURE = "201", "202", "203"
MATCH, BLEND, GRAIN, SAVE = "204", "205", "206", "207"
TINT = "208"

CATALOG: NodeCatalog = image_catalog().node_catalog({n.class_type for n in NODES})
IMAGES = {
    "Composition": "input/composition.png",
    "Palette": "input/palette.png",
    "Texture": "input/texture.png",
}


def _loader(image: str) -> dict[str, Any]:
    return {"class_type": "LoadImage", "inputs": {"image": image}}


def _template() -> dict[str, Any]:
    """The template's own settings, before any surface override or pin."""
    return {
        COMPOSITION: _loader(IMAGES["Composition"]),
        PALETTE: _loader(IMAGES["Palette"]),
        TEXTURE: _loader(IMAGES["Texture"]),
        MATCH: {
            "class_type": "ColorMatch",
            "inputs": {
                "image_ref": [PALETTE, 0],
                "image_target": [COMPOSITION, 0],
                "method": "mkl",
                "strength": 1,
            },
        },
        BLEND: {
            "class_type": "ImageBlend",
            "inputs": {
                "image1": [MATCH, 0],
                "image2": [TEXTURE, 0],
                "blend_factor": 0.5,
                "blend_mode": "normal",
            },
        },
        GRAIN: {
            "class_type": "LayerFilter: AddGrain",
            "inputs": {"image": [BLEND, 0], "grain_power": 0.5, "grain_scale": 1, "grain_sat": 1},
        },
        SAVE: {
            "class_type": "SaveImage",
            "inputs": {"images": [GRAIN, 0], "filename_prefix": "ComfyUI"},
        },
    }


def _surface(template: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Every value input of the template, by node id, with the first overrides applied."""
    values = {
        node_id: {k: v for k, v in node["inputs"].items() if not isinstance(v, list)}
        for node_id, node in template.items()
    }
    values[MATCH]["strength"] = 2.5
    values[BLEND].update(blend_factor=0.15, blend_mode="soft_light")
    return values


def stored_version(root: Path, *, slots_in_goal: bool = False) -> Path:
    """A committed checkout of a three-image version at `root`.

    Surface files override match strength and blend settings, a later file overrides the grain
    power, and a pin holds the match method. A scoring goal, a freeze on the grain scale and the
    three bound image files are present, and nothing writes any of them again.
    """
    template = _template()
    root.mkdir()
    (root / "template.json").write_text(json.dumps(template, indent=2) + "\n")
    (root / "surfaces").mkdir()
    write_yaml(root / "surfaces" / "misc.yaml", _surface(template))
    write_yaml(root / "surfaces" / "zz-tuning.yaml", {GRAIN: {"grain_power": 0.37}})
    declared = [("Composition", COMPOSITION), ("Palette", PALETTE), ("Texture", TEXTURE)]
    if slots_in_goal:
        write_goal(root, input_slots=[{"name": n, "node_id": i} for n, i in declared])
        write_workflow_inputs(root, pins=[(MATCH, "method", "reinhard")])
    else:
        write_goal(root)
        write_workflow_inputs(root, slots=declared, pins=[(MATCH, "method", "reinhard")])
    write_bindings(
        root,
        ("Composition", IMAGES["Composition"], "the scene to keep"),
        ("Palette", IMAGES["Palette"], "the colours to borrow"),
        ("Texture", IMAGES["Texture"], "the surface to add"),
    )
    for name, image in IMAGES.items():
        (root / image).parent.mkdir(exist_ok=True)
        (root / image).write_bytes(f"{name} pixels".encode())
    (root / "clo").mkdir()
    write_yaml(
        root / "clo" / "policy.yaml",
        {
            "objective": {"primary_metric": "score"},
            "platform_policy": {"tuning": {"frozen": [{"node_id": GRAIN, "key": "grain_scale"}]}},
        },
    )
    git(root, "init", "--quiet")
    commit_all(root)
    return root


def frozen_inputs(root: Path) -> set[tuple[str, str]]:
    return {(entry.node_id, entry.key) for entry in load_freezes(root)}


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under `root` outside `.git`, by relative path."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def write(
    checkout: Path,
    version: Any,
    *,
    scope: Collection[str],
    catalog: NodeCatalog = CATALOG,
    bindings: Bindings | None = None,
) -> tuple[str, ...]:
    """Write a draft or a restructured version into `checkout` and return the objections to it.

    No objection means the checkout's files now hold the version, and any objection means no file
    was touched. The writer is imported on the call so a missing one fails each test at its write.
    """
    writer = importlib.import_module("comfy_opt.workflow_files")
    objections: Iterable[str] = writer.write_workflow(
        checkout, version, scope=scope, catalog=catalog, bindings=bindings
    )
    return tuple(objections)
