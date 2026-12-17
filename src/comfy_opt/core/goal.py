from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.output_checks import CHECK_KINDS, check_name

GOAL_FILE = "goal.yaml"
SIDECAR_FILE = "goal.trusted.yaml"
TASK_TYPES = ("text_to_image",)
RESERVED_AXIS_NAMES = frozenset({"weighted_blend", "weighted_blend_std"})
RESERVED_AXIS_PREFIX = "checks."


def _is_reserved_axis_name(name: str) -> bool:
    return name in RESERVED_AXIS_NAMES or name.startswith(RESERVED_AXIS_PREFIX)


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


class InputSlot(_Value):
    name: str
    node_id: str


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
    input_slots: tuple[InputSlot, ...] = ()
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


_KNOWN_KEYS = frozenset(
    {
        "task_type",
        "axes",
        "prompt",
        "negative_prompt",
        "required_elements",
        "optional_elements",
        "forbidden_elements",
        "style_targets",
        "pinned_inputs",
        "input_slots",
        "notes",
    }
)
_ELEMENT_LISTS = ("required_elements", "optional_elements", "forbidden_elements")


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _AxisIn(_Input):
    name: str
    description: str | None = None
    weight: float


class _ElementIn(_Input):
    name: str
    description: str | None = None


class _PinIn(_Input):
    node_id: str
    key: str
    value: Any = None
    trusted: bool = False


class _SlotIn(_Input):
    name: str = Field(min_length=1)
    node_id: str = Field(min_length=1)


class _TopIn(_Input):
    prompt: str | None = None
    negative_prompt: str | None = None
    notes: str | None = None
    style_targets: list[str] | None = None


class _SidecarIn(_Input):
    prompt: str | None = None
    negative_prompt: str | None = None
    style_targets: list[str] | None = None
    notes: str | None = None
    axis_descriptions: dict[str, str] | None = None
    element_descriptions: dict[str, str] | None = None
    trusted_variables: dict[str, str] | None = None
    pinned_input_values: dict[str, dict[str, Any]] | None = None


@dataclass(frozen=True)
class _Held:
    """The names of what the sidecar holds. It carries no sidecar value."""

    prompt: bool = False
    negative_prompt: bool = False
    style_targets: bool = False
    notes: bool = False
    axis_descriptions: frozenset[str] = frozenset()
    element_descriptions: frozenset[str] = frozenset()
    pins: frozenset[tuple[str, str]] = frozenset()


@dataclass(frozen=True)
class _Parsed:
    top: _TopIn
    axes: tuple[_AxisIn, ...]
    elements: dict[str, tuple[_ElementIn, ...]]
    pins: tuple[_PinIn, ...]
    slots: tuple[_SlotIn, ...]
    extra: dict[str, Any]


def _fail(code: str, file: str, message: str) -> ComfyOptError:
    return ComfyOptError(code, f"{file}: {message}", {"file": file})


def _describe(error: ValidationError, prefix: str = "") -> str:
    """Render validation errors from their location and message, never from the input."""
    parts = []
    for item in error.errors(include_input=False, include_url=False, include_context=False):
        where = ".".join(str(p) for p in item["loc"])
        parts.append(f"{prefix}{where}: {item['msg']}" if where else f"{prefix}{item['msg']}")
    return "; ".join(parts)


def _validate[M: BaseModel](model: type[M], data: object, code: str, file: str, label: str) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise _fail(code, file, _describe(exc, f"{label}: " if label else "")) from None


def _as_mapping(value: object, what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _fail("invalid_goal", GOAL_FILE, f"{what} must be a mapping")
    return value


def _parse_axis(index: int, raw: object) -> _AxisIn:
    data = _as_mapping(raw, f"axis #{index}")
    name = data.get("name")
    label = f"axis {name!r}" if isinstance(name, str) else f"axis #{index}"
    weight = data.get("weight")
    if isinstance(weight, bool) or not isinstance(weight, int | float):
        raise _fail("invalid_goal", GOAL_FILE, f"{label}: weight must be a positive number")
    if not math.isfinite(weight) or weight <= 0:
        raise _fail("invalid_goal", GOAL_FILE, f"{label}: weight must be a positive number")
    return _validate(_AxisIn, data, "invalid_goal", GOAL_FILE, label)


def _parse_element(list_name: str, raw: object) -> _ElementIn:
    data = {"name": raw} if isinstance(raw, str) else raw
    if not isinstance(data, Mapping):
        raise _fail("invalid_goal", GOAL_FILE, f"{list_name}: an element is a name or a mapping")
    return _validate(_ElementIn, data, "invalid_goal", GOAL_FILE, list_name)


def _parse_pin(index: int, raw: object) -> _PinIn:
    data = dict(_as_mapping(raw, f"pinned input #{index}"))
    node_id = data.get("node_id")
    if isinstance(node_id, int) and not isinstance(node_id, bool):
        data["node_id"] = str(node_id)
    label = f"pinned input #{index}"
    pin = _validate(_PinIn, data, "invalid_goal", GOAL_FILE, label)
    if "value" not in data and not pin.trusted:
        raise _fail(
            "invalid_goal", GOAL_FILE, f"pinned input {pin.node_id}.{pin.key} has no value"
        )
    return pin


def _parse_slot(index: int, raw: object) -> _SlotIn:
    data = dict(_as_mapping(raw, f"input slot #{index}"))
    node_id = data.get("node_id")
    if isinstance(node_id, int) and not isinstance(node_id, bool):
        data["node_id"] = str(node_id)
    return _validate(_SlotIn, data, "invalid_goal", GOAL_FILE, f"input slot #{index}")


def _list_of(document: Mapping[str, Any], key: str) -> list[Any]:
    value = document.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise _fail("invalid_goal", GOAL_FILE, f"{key} must be a list")
    return value


def _parse_document(document: Mapping[str, Any]) -> _Parsed:
    if "task_type" not in document:
        raise _fail("invalid_goal", GOAL_FILE, "task_type is required")
    task_type = document["task_type"]
    if task_type not in TASK_TYPES:
        raise _fail(
            "invalid_goal",
            GOAL_FILE,
            f"task_type {task_type!r} is not supported; expected one of {', '.join(TASK_TYPES)}",
        )
    raw_axes = _list_of(document, "axes")
    if not raw_axes:
        raise _fail("invalid_goal", GOAL_FILE, "axes must list at least one axis")
    axes = tuple(_parse_axis(i, raw) for i, raw in enumerate(raw_axes))
    seen_axes: set[str] = set()
    for item in axes:
        if _is_reserved_axis_name(item.name):
            raise _fail(
                "invalid_goal",
                GOAL_FILE,
                f"axis {item.name!r} is reserved for the evaluator's aggregate details",
            )
        if item.name in seen_axes:
            raise _fail("invalid_goal", GOAL_FILE, f"axis {item.name!r} is listed twice")
        seen_axes.add(item.name)
    elements = {
        name: tuple(_parse_element(name, raw) for raw in _list_of(document, name))
        for name in _ELEMENT_LISTS
    }
    seen_elements: set[str] = set()
    for items in elements.values():
        for element in items:
            if element.name in seen_elements:
                raise _fail(
                    "invalid_goal", GOAL_FILE, f"element {element.name!r} is used more than once"
                )
            seen_elements.add(element.name)
    for kind in CHECK_KINDS:
        seen_checks: dict[str, str] = {}
        for element in elements[f"{kind}_elements"]:
            check = check_name(kind, element.name)
            if check in seen_checks:
                first = seen_checks[check]
                raise ComfyOptError(
                    "invalid_goal",
                    f"{GOAL_FILE}: elements {first!r} and {element.name!r} both generate "
                    f"the output check {check!r}",
                    {"file": GOAL_FILE, "check": check, "elements": [first, element.name]},
                )
            seen_checks[check] = element.name
    pins = tuple(_parse_pin(i, raw) for i, raw in enumerate(_list_of(document, "pinned_inputs")))
    seen_pins: set[tuple[str, str]] = set()
    for pin in pins:
        if (pin.node_id, pin.key) in seen_pins:
            raise _fail(
                "invalid_goal", GOAL_FILE, f"pinned input {pin.node_id}.{pin.key} is written twice"
            )
        seen_pins.add((pin.node_id, pin.key))
    slots = tuple(_parse_slot(i, raw) for i, raw in enumerate(_list_of(document, "input_slots")))
    seen_slots: set[str] = set()
    for slot in slots:
        if slot.name in seen_slots:
            raise _fail("invalid_goal", GOAL_FILE, f"input slot {slot.name!r} is listed twice")
        seen_slots.add(slot.name)
    top = _validate(
        _TopIn,
        {k: document[k] for k in ("prompt", "negative_prompt", "notes", "style_targets")
         if k in document},
        "invalid_goal",
        GOAL_FILE,
        "",
    )
    extra = {k: v for k, v in document.items() if k not in _KNOWN_KEYS}
    return _Parsed(top, axes, elements, pins, slots, extra)


def _parse_sidecar(sidecar: Mapping[str, Any], parsed: _Parsed) -> _SidecarIn:
    data = dict(sidecar)
    values = data.get("pinned_input_values")
    if isinstance(values, Mapping):
        data["pinned_input_values"] = {str(k): v for k, v in values.items()}
    model = _validate(_SidecarIn, data, "invalid_sidecar", SIDECAR_FILE, "")
    axis_names = {a.name for a in parsed.axes}
    for name in model.axis_descriptions or {}:
        if name not in axis_names:
            raise _fail("invalid_sidecar", SIDECAR_FILE, f"axis {name!r} is not in {GOAL_FILE}")
    element_names = {e.name for items in parsed.elements.values() for e in items}
    for name in model.element_descriptions or {}:
        if name not in element_names:
            raise _fail("invalid_sidecar", SIDECAR_FILE, f"element {name!r} is not in {GOAL_FILE}")
    pin_keys = {(p.node_id, p.key) for p in parsed.pins}
    for node_id, keys in (model.pinned_input_values or {}).items():
        for key in keys:
            if (node_id, key) not in pin_keys:
                raise _fail(
                    "invalid_sidecar",
                    SIDECAR_FILE,
                    f"pinned input {node_id}.{key} is not in {GOAL_FILE}",
                )
    return model


def _held_names(model: _SidecarIn) -> _Held:
    fields = model.model_fields_set
    return _Held(
        prompt="prompt" in fields,
        negative_prompt="negative_prompt" in fields,
        style_targets="style_targets" in fields,
        notes="notes" in fields,
        axis_descriptions=frozenset(model.axis_descriptions or {}),
        element_descriptions=frozenset(model.element_descriptions or {}),
        pins=frozenset(
            (node_id, key)
            for node_id, keys in (model.pinned_input_values or {}).items()
            for key in keys
        ),
    )


def _build_goal(parsed: _Parsed, held: _Held) -> Goal:
    """Build the non-trusted half from `goal.yaml` and the names of held fields only."""
    for axis in parsed.axes:
        if axis.description is None and axis.name not in held.axis_descriptions:
            raise _fail("invalid_goal", GOAL_FILE, f"axis {axis.name!r} has no description")
    total = sum(a.weight for a in parsed.axes)
    axes = tuple(
        GoalAxis(
            name=a.name,
            description=None if a.name in held.axis_descriptions else a.description,
            weight=a.weight / total,
        )
        for a in parsed.axes
    )

    def elements(name: str) -> tuple[GoalElement, ...]:
        return tuple(
            GoalElement(
                name=e.name,
                description=None if e.name in held.element_descriptions else e.description,
            )
            for e in parsed.elements[name]
        )

    pins = []
    for pin in parsed.pins:
        withheld = pin.trusted or (pin.node_id, pin.key) in held.pins
        pins.append(
            PinnedInput(
                node_id=pin.node_id,
                key=pin.key,
                value=None if withheld else pin.value,
                trusted=pin.trusted,
            )
        )
    top = parsed.top
    return Goal(
        task_type="text_to_image",
        axes=axes,
        prompt=None if held.prompt else top.prompt,
        negative_prompt=None if held.negative_prompt else top.negative_prompt,
        required_elements=elements("required_elements"),
        optional_elements=elements("optional_elements"),
        forbidden_elements=elements("forbidden_elements"),
        style_targets=() if held.style_targets else tuple(top.style_targets or ()),
        pinned_inputs=tuple(pins),
        input_slots=tuple(InputSlot(name=s.name, node_id=s.node_id) for s in parsed.slots),
        notes=None if held.notes else top.notes,
        extra_context=dict(parsed.extra),
    )


def _build_trusted(model: _SidecarIn) -> TrustedGoal:
    return TrustedGoal(
        prompt=model.prompt,
        negative_prompt=model.negative_prompt,
        axis_descriptions=dict(model.axis_descriptions or {}),
        element_descriptions=dict(model.element_descriptions or {}),
        style_targets=tuple(model.style_targets or ()),
        notes=model.notes,
        variables=dict(model.trusted_variables or {}),
        pinned_input_values={k: dict(v) for k, v in (model.pinned_input_values or {}).items()},
    )


def partition_goal(
    document: Mapping[str, Any], sidecar: Mapping[str, Any] | None
) -> GoalPartition:
    """Validate a parsed `goal.yaml` and, when given, a parsed `goal.trusted.yaml`."""
    parsed = _parse_document(document)
    if sidecar is None:
        return GoalPartition(goal=_build_goal(parsed, _Held()), trusted=None)
    model = _parse_sidecar(sidecar, parsed)
    held = _held_names(model)
    for pin in parsed.pins:
        if pin.trusted and (pin.node_id, pin.key) not in held.pins:
            raise _fail(
                "invalid_sidecar",
                SIDECAR_FILE,
                f"pinned input {pin.node_id}.{pin.key} is flagged trusted but has no value",
            )
    return GoalPartition(goal=_build_goal(parsed, held), trusted=_build_trusted(model))
