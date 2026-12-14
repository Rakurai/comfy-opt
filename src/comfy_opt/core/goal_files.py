from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, SIDECAR_FILE, GoalPartition, partition_goal


def _read_mapping(path: Path, code: str, file: str) -> Mapping[str, Any]:
    """Parse a yaml file that must hold a mapping; messages never carry file content."""
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError:
        raise ComfyOptError(code, f"{file}: cannot be read", {"file": file}) from None
    except (yaml.YAMLError, ValueError):
        raise ComfyOptError(code, f"{file}: is not valid yaml", {"file": file}) from None
    if not isinstance(document, Mapping):
        raise ComfyOptError(code, f"{file}: must be a mapping", {"file": file})
    return document


def load_goal(directory: Path) -> GoalPartition:
    """Read `goal.yaml` and, when it exists, `goal.trusted.yaml` from `directory`."""
    goal_path = directory / GOAL_FILE
    if not os.path.lexists(goal_path):
        raise ComfyOptError(
            "goal_not_found", f"{GOAL_FILE}: not found in {directory}", {"file": GOAL_FILE}
        )
    document = _read_mapping(goal_path, "invalid_goal", GOAL_FILE)
    sidecar_path = directory / SIDECAR_FILE
    sidecar = (
        _read_mapping(sidecar_path, "invalid_sidecar", SIDECAR_FILE)
        if os.path.lexists(sidecar_path)
        else None
    )
    return partition_goal(document, sidecar)
