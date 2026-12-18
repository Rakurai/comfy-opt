"""Loading `goal.yaml` from a directory."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal_files import load_goal
from tests.support.goals import axis, goal_document

GOAL = "goal.yaml"


def test_a_goal_file_loads_with_normalized_weights(tmp_path: Path) -> None:
    document = goal_document(axes=[axis("adherence", 3, "Follows the prompt"), axis("realism", 1)])
    (tmp_path / GOAL).write_text(yaml.safe_dump(document, sort_keys=False))

    goal = load_goal(tmp_path)

    assert goal.axes[0].description == "Follows the prompt"
    assert [a.weight for a in goal.axes] == pytest.approx([0.75, 0.25])


@pytest.mark.parametrize("content", ["axes: [unclosed", "- a\n- list\n"])
def test_a_malformed_goal_fails_naming_its_file(tmp_path: Path, content: str) -> None:
    (tmp_path / GOAL).write_text(content)

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "invalid_goal"
    assert raised.value.details["file"] == GOAL


def test_a_missing_goal_fails_with_its_own_code(tmp_path: Path) -> None:
    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "goal_not_found"
