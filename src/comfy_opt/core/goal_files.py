from __future__ import annotations

import os
from pathlib import Path

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, SIDECAR_FILE, GoalPartition, partition_goal
from comfy_opt.core.yaml_mapping import read_mapping


def load_goal(directory: Path, trusted_dir: Path | None = None) -> GoalPartition:
    """Read `goal.yaml` from `directory` and, when it exists, `goal.trusted.yaml` from
    `trusted_dir` (default `directory`), the chain's checkout when `directory` is a worktree."""
    goal_path = directory / GOAL_FILE
    if not os.path.lexists(goal_path):
        raise ComfyOptError(
            "goal_not_found", f"{GOAL_FILE}: not found in {directory}", {"file": GOAL_FILE}
        )
    document = read_mapping(goal_path, "invalid_goal", GOAL_FILE)
    sidecar_path = (trusted_dir or directory) / SIDECAR_FILE
    sidecar = (
        read_mapping(sidecar_path, "invalid_sidecar", SIDECAR_FILE)
        if os.path.lexists(sidecar_path)
        else None
    )
    return partition_goal(document, sidecar)
