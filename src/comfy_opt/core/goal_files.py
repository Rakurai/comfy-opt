from __future__ import annotations

import os
from pathlib import Path

from comfy_opt.core.goal import GOAL_FILE, Goal, parse_goal
from comfy_opt.core.yaml_mapping import read_mapping


def load_goal(directory: Path) -> Goal | None:
    """Read and validate `goal.yaml` under `directory`; `None` when the project has no goal."""
    path = directory / GOAL_FILE
    if not os.path.lexists(path):
        return None
    return parse_goal(read_mapping(path, "invalid_goal", GOAL_FILE))
