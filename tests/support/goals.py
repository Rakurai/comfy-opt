"""Builders for goal documents."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import Goal, parse_goal


def axis(name: str, weight: float, description: str | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "description": description if description is not None else f"What {name} means",
        "weight": weight,
    }


def goal_document(**changes: Any) -> dict[str, Any]:
    """A valid text-to-image goal.yaml with weights 3, 1, 1; `changes` replace top-level keys."""
    document: dict[str, Any] = {
        "task_type": "text_to_image",
        "axes": [axis("adherence", 3), axis("realism", 1), axis("composition", 1)],
    }
    document.update(changes)
    return document


def load(document: Mapping[str, Any]) -> Goal:
    return parse_goal(document)


def failure(document: Mapping[str, Any]) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        parse_goal(document)
    return raised.value
