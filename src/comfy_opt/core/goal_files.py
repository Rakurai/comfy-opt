from __future__ import annotations

import os
from pathlib import Path

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, Goal, parse_goal
from comfy_opt.core.yaml_mapping import read_mapping


def load_goal(directory: Path) -> Goal:
    """Read and validate `goal.yaml` under `directory`."""
    path = directory / GOAL_FILE
    if not os.path.lexists(path):
        raise ComfyOptError(
            "goal_not_found", f"{GOAL_FILE}: not found in {directory}", {"file": GOAL_FILE}
        )
    return parse_goal(read_mapping(path, "invalid_goal", GOAL_FILE))


def load_optional_goal(directory: Path) -> Goal | None:
    """The goal under `directory`, `None` without a `goal.yaml`; a malformed one raises."""
    if not os.path.lexists(directory / GOAL_FILE):
        return None
    return load_goal(directory)
