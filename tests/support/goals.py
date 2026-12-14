"""Builders for goal documents and a walker over everything an object can reach."""

from __future__ import annotations

import gc
from collections.abc import Mapping
from types import BuiltinFunctionType, FunctionType, MethodType, ModuleType
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GoalPartition, partition_goal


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


def load(document: Mapping[str, Any], sidecar: Mapping[str, Any] | None = None) -> GoalPartition:
    return partition_goal(document, sidecar)


def failure(
    document: Mapping[str, Any], sidecar: Mapping[str, Any] | None = None
) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        partition_goal(document, sidecar)
    return raised.value


def reachable(root: object) -> list[object]:
    """Every object reachable from `root` through instance state, not through classes or code."""
    seen: set[int] = set()
    found: list[object] = []
    stack = [root]
    while stack:
        obj = stack.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, type | ModuleType | FunctionType | BuiltinFunctionType | MethodType):
            continue
        found.append(obj)
        if not isinstance(obj, str):
            stack.extend(gc.get_referents(obj))
    return found


def reachable_strings(root: object) -> set[str]:
    return {obj for obj in reachable(root) if isinstance(obj, str)}
