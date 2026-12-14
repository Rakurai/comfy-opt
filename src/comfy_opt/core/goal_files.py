from __future__ import annotations

from pathlib import Path

from comfy_opt.core.goal import GoalPartition


def load_goal(directory: Path) -> GoalPartition:
    """Read `goal.yaml` and, when it exists, `goal.trusted.yaml` from `directory`."""
    raise NotImplementedError
