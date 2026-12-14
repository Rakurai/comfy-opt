"""R4 and R8 at the files: sidecar existence opts into trust, and a bad sidecar is never ignored."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal_files import load_goal
from tests.support.goals import axis, goal_document, reachable_strings

GOAL = "goal.yaml"
SIDECAR = "goal.trusted.yaml"


def write_goal(directory: Path, document: dict[str, Any] | None = None) -> None:
    (directory / GOAL).write_text(yaml.safe_dump(document or goal_document(), sort_keys=False))


def write_sidecar(directory: Path, document: dict[str, Any]) -> None:
    (directory / SIDECAR).write_text(yaml.safe_dump(document))


def test_a_goal_without_a_sidecar_file_loads_whole_into_the_non_trusted_half(
    tmp_path: Path,
) -> None:
    write_goal(
        tmp_path,
        goal_document(
            axes=[axis("adherence", 3, "Follows the prompt"), axis("realism", 1)],
            prompt="a lighthouse",
        ),
    )

    partition = load_goal(tmp_path)

    assert partition.trusted is None
    assert partition.goal.prompt == "a lighthouse"
    assert partition.goal.axes[0].description == "Follows the prompt"
    assert [a.weight for a in partition.goal.axes] == pytest.approx([0.75, 0.25])


def test_a_sidecar_file_splits_the_goal_as_the_pure_loader_does(tmp_path: Path) -> None:
    write_goal(
        tmp_path,
        goal_document(axes=[axis("adherence", 3, "HELD"), axis("realism", 1)], prompt="HELD"),
    )
    write_sidecar(
        tmp_path,
        {
            "prompt": "SECRET prompt",
            "axis_descriptions": {"adherence": "SECRET adherence"},
            "trusted_variables": {"brand": "SECRET brand"},
        },
    )

    partition = load_goal(tmp_path)

    assert partition.goal.prompt is None
    assert [a.name for a in partition.goal.axes] == ["adherence", "realism"]
    assert partition.goal.axes[0].description is None
    assert not any("SECRET" in s or "HELD" in s for s in reachable_strings(partition.goal))
    assert partition.trusted is not None
    assert partition.trusted.prompt == "SECRET prompt"
    assert partition.trusted.axis_descriptions == {"adherence": "SECRET adherence"}
    assert partition.trusted.variables == {"brand": "SECRET brand"}


def test_extra_context_keeps_the_order_the_file_wrote_it_in(tmp_path: Path) -> None:
    (tmp_path / GOAL).write_text(
        "task_type: text_to_image\n"
        "zeta: 1\n"
        "axes:\n"
        "  - {name: adherence, description: Follows the prompt, weight: 1}\n"
        "alpha: 2\n"
        "middle: 3\n"
    )

    assert list(load_goal(tmp_path).goal.extra_context) == ["zeta", "alpha", "middle"]


@pytest.mark.parametrize(
    "content",
    [
        "prompt: [unclosed",
        "- a\n- list\n",
        "just a string\n",
    ],
    ids=["invalid yaml", "a list", "a scalar"],
)
def test_a_malformed_sidecar_fails_naming_the_file_and_is_never_ignored(
    tmp_path: Path, content: str
) -> None:
    write_goal(tmp_path)
    (tmp_path / SIDECAR).write_text(content)

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "invalid_sidecar"
    assert SIDECAR in raised.value.message
    assert raised.value.details["file"] == SIDECAR


def test_an_unreadable_sidecar_fails_naming_the_file(tmp_path: Path) -> None:
    write_goal(tmp_path)
    (tmp_path / SIDECAR).mkdir()

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "invalid_sidecar"
    assert SIDECAR in raised.value.message


def test_a_sidecar_that_fails_validation_does_not_fall_back_to_a_goal_without_trust(
    tmp_path: Path,
) -> None:
    write_goal(tmp_path, goal_document(prompt="HELD prompt"))
    write_sidecar(tmp_path, {"prompt": ["not", "a", "string"]})

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "invalid_sidecar"
    assert "prompt" in raised.value.message
    assert "HELD" not in raised.value.message


@pytest.mark.parametrize("content", ["axes: [unclosed", "- a\n- list\n"])
def test_a_malformed_goal_fails_naming_its_file(tmp_path: Path, content: str) -> None:
    (tmp_path / GOAL).write_text(content)

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "invalid_goal"
    assert raised.value.details["file"] == GOAL
    assert GOAL in raised.value.message


def test_a_missing_goal_fails_with_its_own_code_even_when_a_sidecar_exists(tmp_path: Path) -> None:
    write_sidecar(tmp_path, {"prompt": "SECRET"})

    with pytest.raises(ComfyOptError) as raised:
        load_goal(tmp_path)

    assert raised.value.code == "goal_not_found"
    assert GOAL in raised.value.message
