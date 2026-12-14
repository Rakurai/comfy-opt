from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True)


class GoalAxis(_Value):
    name: str
    description: str | None
    weight: float


class GoalElement(_Value):
    name: str
    description: str | None = None


class PinnedInput(_Value):
    node_id: str
    key: str
    value: Any | None
    trusted: bool = False


class Goal(_Value):
    """The non-trusted half of a goal: everything a frontier role may read."""

    task_type: Literal["text_to_image"]
    axes: tuple[GoalAxis, ...]
    prompt: str | None
    negative_prompt: str | None
    required_elements: tuple[GoalElement, ...]
    optional_elements: tuple[GoalElement, ...]
    forbidden_elements: tuple[GoalElement, ...]
    style_targets: tuple[str, ...]
    pinned_inputs: tuple[PinnedInput, ...]
    notes: str | None
    extra_context: dict[str, Any]


class TrustedGoal(_Value):
    """The trusted half of a goal: the content the sidecar holds."""

    prompt: str | None
    negative_prompt: str | None
    axis_descriptions: dict[str, str]
    element_descriptions: dict[str, str]
    style_targets: tuple[str, ...]
    notes: str | None
    variables: dict[str, str]
    pinned_input_values: dict[str, dict[str, Any]]


class GoalPartition(_Value):
    goal: Goal
    trusted: TrustedGoal | None


def partition_goal(
    document: Mapping[str, Any], sidecar: Mapping[str, Any] | None
) -> GoalPartition:
    """Validate a parsed `goal.yaml` and, when given, a parsed `goal.trusted.yaml`."""
    raise NotImplementedError
