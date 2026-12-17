"""What the visual analyst is shown of a goal and what it must answer.

The view lists the goal's axes and elements, each with the description the analyst reads.
`response_schema` turns a view into the strict JSON schema the endpoint answers under, and
`parse_critique` checks an answer against that same schema, so the contract with the endpoint and
the check on its reply cannot drift apart. Nothing here makes a call; the client lives outside core.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.goal import GoalPartition
from comfy_opt.core.run_record import DETECTIONS, Detection


class AnalystUnavailable(Exception):
    """The analyst could not be reached or answered with an error, after its retries."""


class AnalystMalformed(Exception):
    """The analyst answered, but never in the shape the view requires, after its retries."""


class CritiqueInvalid(ValueError):
    """A reply does not match the view it was asked under."""


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True)


class ViewItem(_Value):
    name: str
    description: str | None


class AnalystView(_Value):
    axes: tuple[ViewItem, ...]
    elements: tuple[ViewItem, ...]


class AxisFinding(_Value):
    score: float
    rationale: str


class ElementFinding(_Value):
    detection: Detection
    note: str


class Critique(_Value):
    axes: dict[str, AxisFinding]
    elements: dict[str, ElementFinding]
    issues: tuple[str, ...]
    positive_traits: tuple[str, ...]
    improvement_pressure: str


def analyst_view(partition: GoalPartition) -> AnalystView:
    """The goal's axes in goal order, then its elements: required, optional, forbidden. A
    description comes from the trusted half when the sidecar holds it, else from the goal file."""
    trusted = partition.trusted
    held_axes = trusted.axis_descriptions if trusted else {}
    held_elements = trusted.element_descriptions if trusted else {}
    goal = partition.goal
    axes = tuple(
        ViewItem(name=a.name, description=held_axes.get(a.name, a.description)) for a in goal.axes
    )
    elements = tuple(
        ViewItem(name=e.name, description=held_elements.get(e.name, e.description))
        for group in (goal.required_elements, goal.optional_elements, goal.forbidden_elements)
        for e in group
    )
    return AnalystView(axes=axes, elements=elements)


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _strings() -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}}


def response_schema(view: AnalystView) -> dict[str, Any]:
    """The strict JSON schema of a critique: every axis and element required by name, nothing
    else allowed, scores in [0, 1] and detections from the shared vocabulary."""
    axis = _object({"score": {"type": "number", "minimum": 0, "maximum": 1}, "rationale": _text()})
    element = _object({"detection": {"type": "string", "enum": list(DETECTIONS)}, "note": _text()})
    return _object(
        {
            "axes": _object({item.name: axis for item in view.axes}),
            "elements": _object({item.name: element for item in view.elements}),
            "issues": _strings(),
            "positive_traits": _strings(),
            "improvement_pressure": _text(),
        }
    )


def _text() -> dict[str, Any]:
    return {"type": "string"}


def _check(value: object, schema: Mapping[str, Any], path: str) -> None:
    """Raise `CritiqueInvalid` unless `value` matches the subset of JSON schema `response_schema`
    uses: object, array, string, number, enum, minimum, maximum, required and
    additionalProperties."""
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            raise CritiqueInvalid(f"{path} must be an object")
        properties: Mapping[str, Any] = schema["properties"]
        for name in schema["required"]:
            if name not in value:
                raise CritiqueInvalid(f"{path}.{name} is missing")
        for name, item in value.items():
            if name not in properties:
                raise CritiqueInvalid(f"{path}.{name} is not expected")
            _check(item, properties[name], f"{path}.{name}")
    elif kind == "array":
        if not isinstance(value, list):
            raise CritiqueInvalid(f"{path} must be a list")
        for index, item in enumerate(value):
            _check(item, schema["items"], f"{path}[{index}]")
    elif kind == "string":
        if not isinstance(value, str):
            raise CritiqueInvalid(f"{path} must be a string")
        if "enum" in schema and value not in schema["enum"]:
            raise CritiqueInvalid(f"{path} must be one of {', '.join(schema['enum'])}")
    else:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise CritiqueInvalid(f"{path} must be a number")
        low, high = schema["minimum"], schema["maximum"]
        if not low <= value <= high:
            raise CritiqueInvalid(f"{path} must be between {low} and {high}")


def parse_critique(view: AnalystView, text: str) -> Critique:
    """The critique `text` holds, or `CritiqueInvalid` when it is not JSON or does not match the
    view's schema exactly."""
    try:
        document = json.loads(text)
    except ValueError as error:
        raise CritiqueInvalid("the reply is not JSON") from error
    _check(document, response_schema(view), "response")
    return Critique.model_validate(document)
