"""Loading `goal.yaml` from a directory."""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal_files import load_goal

GOAL = "goal.yaml"


@pytest.mark.parametrize("content", ["axes: [unclosed", "- a\n- list\n"])
def test_a_malformed_goal_fails_naming_its_file(tmp_path: Path, content: str) -> None:
    (tmp_path / GOAL).write_text(content)

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "invalid_goal"
    assert raised.value.details["file"] == GOAL


def test_a_missing_goal_is_no_goal(tmp_path: Path) -> None:
    assert load_goal(tmp_path) is None
