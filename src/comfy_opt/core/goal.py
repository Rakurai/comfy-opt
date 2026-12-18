from __future__ import annotations

from collections.abc import Hashable, Mapping
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.output_checks import CHECK_KINDS, check_name

GOAL_FILE = "goal.yaml"
TASK_TYPES = ("text_to_image",)
RESERVED_AXIS_NAMES = frozenset({"weighted_blend", "weighted_blend_std"})
RESERVED_AXIS_PREFIX = "checks."

_ELEMENT_LISTS = ("required_elements", "optional_elements", "forbidden_elements")


def _is_reserved_axis_name(name: str) -> bool:
    return name in RESERVED_AXIS_NAMES or name.startswith(RESERVED_AXIS_PREFIX)


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True)


class GoalAxis(_Value):
    name: str
    description: str
    weight: float
    """The axis's share of the blend: weights are normalized to sum to 1."""


class GoalElement(_Value):
    name: str
    description: str | None = None


class PinnedInput(_Value):
    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: str
    key: str
    value: Any


class InputSlot(_Value):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    node_id: str = Field(min_length=1)


class Goal(_Value):
    task_type: Literal["text_to_image"]
    axes: tuple[GoalAxis, ...]
    required_elements: tuple[GoalElement, ...]
    optional_elements: tuple[GoalElement, ...]
    forbidden_elements: tuple[GoalElement, ...]
    pinned_inputs: tuple[PinnedInput, ...]
    input_slots: tuple[InputSlot, ...] = ()


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _AxisIn(_Input):
    name: str
    description: str
    weight: Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]


class _ElementIn(_Input):
    name: str
    description: str | None = None


class _Source(NamedTuple):
    """The file a parsed declaration came from, and the error code its failures carry."""

    code: str
    file: str


_GOAL = _Source("invalid_goal", GOAL_FILE)


def _fail(message: str, source: _Source = _GOAL) -> ComfyOptError:
    return ComfyOptError(source.code, f"{source.file}: {message}", {"file": source.file})


def _validate[M: BaseModel](model: type[M], data: object, label: str, source: _Source) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        # Locations and messages only: never echo the input.
        parts = [
            ".".join(str(p) for p in item["loc"]) + f": {item['msg']}"
            for item in error.errors(include_input=False, include_url=False, include_context=False)
        ]
        raise _fail(f"{label}: {'; '.join(parts)}", source) from None


def _entries(document: Mapping[str, Any], key: str, source: _Source) -> list[Any]:
    value = document.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise _fail(f"{key} must be a list", source)
    return value


def _mapping(raw: object, label: str, source: _Source = _GOAL) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise _fail(f"{label} must be a mapping", source)
    data = dict(raw)
    if isinstance(data.get("node_id"), int) and not isinstance(data["node_id"], bool):
        data["node_id"] = str(data["node_id"])
    return data


def _unique(names: list[Hashable], what: str, source: _Source = _GOAL) -> None:
    seen: set[Hashable] = set()
    for name in names:
        if name in seen:
            shown = ".".join(name) if isinstance(name, tuple) else name
            raise _fail(f"{what} {shown!r} is listed twice", source)
        seen.add(name)


def parse_declarations(
    document: Mapping[str, Any], code: str, file: str
) -> tuple[tuple[InputSlot, ...], tuple[PinnedInput, ...]]:
    """The `input_slots` and `pinned_inputs` of a parsed `file`: the entries a goal and the
    workflow inputs share. Failures carry `code` and name `file`. A pin is identified by its
    (node id, key) pair, with both parts opaque, so ("a.b", "c") and ("a", "b.c") differ."""
    source = _Source(code, file)
    pins = tuple(
        _validate(
            PinnedInput, _mapping(raw, f"pinned input #{i}", source), f"pinned input #{i}", source
        )
        for i, raw in enumerate(_entries(document, "pinned_inputs", source))
    )
    _unique([(p.node_id, p.key) for p in pins], "pinned input", source)
    slots = tuple(
        _validate(InputSlot, _mapping(raw, f"input slot #{i}", source), f"input slot #{i}", source)
        for i, raw in enumerate(_entries(document, "input_slots", source))
    )
    _unique([s.name for s in slots], "input slot", source)
    return slots, pins


def parse_goal(document: Mapping[str, Any]) -> Goal:
    """Validate a parsed `goal.yaml`; axis weights are normalized to sum to 1."""
    unknown = sorted(
        str(k)
        for k in document
        if k not in {"task_type", "axes", "pinned_inputs", "input_slots", *_ELEMENT_LISTS}
    )
    if unknown:
        raise _fail(f"unknown keys: {', '.join(unknown)}")
    task_type = document.get("task_type")
    if task_type not in TASK_TYPES:
        raise _fail(f"task_type must be one of {', '.join(TASK_TYPES)}")

    raw_axes = _entries(document, "axes", _GOAL)
    if not raw_axes:
        raise _fail("axes must list at least one axis")
    parsed_axes = [
        _validate(_AxisIn, _mapping(raw, f"axis #{i}"), f"axis #{i}", _GOAL)
        for i, raw in enumerate(raw_axes)
    ]
    _unique([a.name for a in parsed_axes], "axis")
    for axis in parsed_axes:
        if _is_reserved_axis_name(axis.name):
            raise _fail(f"axis {axis.name!r} is reserved for the evaluator's aggregate details")
    total = sum(a.weight for a in parsed_axes)
    axes = tuple(
        GoalAxis(name=a.name, description=a.description, weight=a.weight / total)
        for a in parsed_axes
    )

    elements: dict[str, tuple[GoalElement, ...]] = {}
    for list_name in _ELEMENT_LISTS:
        items = []
        for raw in _entries(document, list_name, _GOAL):
            data = {"name": raw} if isinstance(raw, str) else _mapping(raw, f"{list_name} entry")
            parsed = _validate(_ElementIn, data, list_name, _GOAL)
            items.append(GoalElement(name=parsed.name, description=parsed.description))
        elements[list_name] = tuple(items)
    _unique([e.name for items in elements.values() for e in items], "element")
    for kind in CHECK_KINDS:
        by_check: dict[str, str] = {}
        for element in elements[f"{kind}_elements"]:
            check = check_name(kind, element.name)
            if check in by_check:
                first = by_check[check]
                raise ComfyOptError(
                    "invalid_goal",
                    f"{GOAL_FILE}: elements {first!r} and {element.name!r} both generate "
                    f"the output check {check!r}",
                    {"file": GOAL_FILE, "check": check, "elements": [first, element.name]},
                )
            by_check[check] = element.name

    slots, pins = parse_declarations(document, _GOAL.code, _GOAL.file)

    return Goal(
        task_type="text_to_image",
        axes=axes,
        required_elements=elements["required_elements"],
        optional_elements=elements["optional_elements"],
        forbidden_elements=elements["forbidden_elements"],
        pinned_inputs=pins,
        input_slots=slots,
    )
