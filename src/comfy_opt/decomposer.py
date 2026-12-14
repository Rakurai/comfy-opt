from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.decomposition import decompose
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.surfaces import write_surfaces


class DecomposeResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    target: str
    surfaces: list[str]
    nodes: int


def decompose_target(target: Path) -> DecomposeResult:
    """Regenerate `target`'s surface files from its current `template.json`.

    Validates the target and template before writing, so a failure changes nothing.
    """
    if not (
        target.is_dir()
        and (target / "template.json").is_file()
        and (target / "clo" / "manifest.json").is_file()
    ):
        raise ComfyOptError(
            "not_an_experiment_target",
            f"{target} is not an experiment target",
            {"target": str(target)},
        )
    template = _read_template(target / "template.json")
    surfaces = write_surfaces(target, template)
    nodes = sum(len(entries) for entries in decompose(template).values())
    return DecomposeResult(target=str(target.resolve()), surfaces=sorted(surfaces), nodes=nodes)


def _invalid(path: Path, reason: str) -> ComfyOptError:
    return ComfyOptError(
        "invalid_template", f"{path} is {reason}", {"template": str(path)}
    )


def _read_template(path: Path) -> dict[str, Any]:
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        raise _invalid(path, f"not readable JSON: {error}") from error
    if not isinstance(document, dict):
        raise _invalid(path, "not a JSON object")
    for node_id, node in document.items():
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("inputs"), dict)
            or not isinstance(node.get("class_type"), str)
        ):
            raise _invalid(path, f"holding node {node_id!r} that is not a node object")
    return document
