"""Import-time checks over a target's files, reported as findings."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.bindings import (
    BINDINGS_FILE,
    IMAGE_LOADER_CLASSES,
    Bindings,
    image_exists,
    load_bindings,
)
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, GoalPartition, InputSlot
from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.policy import POLICY_FILE, WEIGHTED_BLEND, Policy, load_policy
from comfy_opt.core.yaml_mapping import read_mapping

TEMPLATE_FILE = "template.json"
SURFACES_DIR = "surfaces"

LONG_PROSE_CHARS = 200

type Severity = Literal["error", "warning"]
type Rule = Literal[
    "goal_invalid",
    "policy_invalid",
    "file_unreadable",
    "surface_node_unknown",
    "surface_key_unknown",
    "template_input_unsurfaced",
    "freeze_node_unknown",
    "freeze_key_unknown",
    "pin_node_unknown",
    "pin_key_unknown",
    "primary_metric_unknown_axis",
    "extra_context_long_prose",
    "trusted_pin_without_value",
    "bindings_invalid",
    "slot_node_unknown",
    "slot_node_not_image_loader",
    "slot_unbound",
    "binding_slot_unknown",
    "binding_image_missing",
    "model_file_missing",
]


class FindingTarget(BaseModel):
    model_config = ConfigDict(frozen=True)

    file: str | None = None
    node_id: str | None = None
    key: str | None = None


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True)

    severity: Severity
    rule: Rule
    message: str
    target: FindingTarget


def check_target(target: Path) -> tuple[Finding, ...]:
    """Run every import-time check on the files under `target`.

    Reads files only and never raises for their content: an unreadable or invalid file is a
    finding, and checks that depend on it are skipped.
    """
    findings: list[Finding] = []
    goal = _load_goal(target, findings)
    policy = _load_policy(target, findings)
    if policy is not None and goal is not None:
        findings.extend(_check_primary_metric(policy, goal))
    if goal is not None:
        findings.extend(_check_long_prose(goal))
        findings.extend(_check_trusted_pins(goal))
    template = _load_template(target, findings)
    surfaces = _load_surfaces(target, findings)
    if template is not None:
        if surfaces is not None:
            findings.extend(_check_surfaces(template, surfaces))
        if policy is not None:
            findings.extend(_check_freezes(template, policy))
        if goal is not None:
            findings.extend(_check_pins(template, goal))
            findings.extend(_check_slot_nodes(template, goal.goal.input_slots))
    if goal is not None:
        findings.extend(check_bindings(target, goal.goal.input_slots))
    return tuple(findings)


def check_bindings(target: Path, slots: tuple[InputSlot, ...]) -> tuple[Finding, ...]:
    """Load `bindings.yaml` under `target` against the declared slots and the files on disk.

    Reports a bindings file that does not load, a slot with no binding, a binding for an
    undeclared slot and a bound image that does not exist.
    """
    try:
        bindings = load_bindings(target)
    except ComfyOptError as error:
        return (
            Finding(
                severity="error",
                rule="bindings_invalid",
                message=error.message,
                target=FindingTarget(file=BINDINGS_FILE),
            ),
        )
    return tuple(_compare_bindings(target, slots, bindings))


def _load_goal(target: Path, findings: list[Finding]) -> GoalPartition | None:
    try:
        return load_goal(target)
    except ComfyOptError as error:
        file = error.details.get("file")
        findings.append(
            Finding(
                severity="error",
                rule="goal_invalid",
                message=error.message,
                target=FindingTarget(file=file if isinstance(file, str) else GOAL_FILE),
            )
        )
        return None


def _load_policy(target: Path, findings: list[Finding]) -> Policy | None:
    try:
        return load_policy(target)
    except ComfyOptError as error:
        findings.append(
            Finding(
                severity="error",
                rule="policy_invalid",
                message=error.message,
                target=FindingTarget(file=POLICY_FILE),
            )
        )
        return None


def _check_primary_metric(policy: Policy, goal: GoalPartition) -> Iterator[Finding]:
    declared = {axis.name for axis in goal.goal.axes}
    if policy.primary_metric == WEIGHTED_BLEND or policy.primary_metric in declared:
        return
    yield Finding(
        severity="error",
        rule="primary_metric_unknown_axis",
        message=(
            f"primary metric {policy.primary_metric!r} is neither {WEIGHTED_BLEND} "
            "nor a declared goal axis"
        ),
        target=FindingTarget(file=POLICY_FILE),
    )


def _has_long_string(value: Any) -> bool:
    if isinstance(value, str):
        return len(value) >= LONG_PROSE_CHARS
    if isinstance(value, Mapping):
        return any(_has_long_string(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_long_string(item) for item in value)
    return False


def _check_long_prose(goal: GoalPartition) -> Iterator[Finding]:
    for key, value in goal.goal.extra_context.items():
        if _has_long_string(value):
            yield Finding(
                severity="warning",
                rule="extra_context_long_prose",
                message=(
                    f"extra context {key!r} holds a string of {LONG_PROSE_CHARS} characters "
                    "or more; move prose to a declared field or the trusted sidecar"
                ),
                target=FindingTarget(file=GOAL_FILE),
            )


def _check_trusted_pins(goal: GoalPartition) -> Iterator[Finding]:
    supplied = goal.trusted.pinned_input_values if goal.trusted is not None else {}
    for pin in goal.goal.pinned_inputs:
        if pin.trusted and pin.key not in supplied.get(pin.node_id, {}):
            yield Finding(
                severity="error",
                rule="trusted_pin_without_value",
                message=f"pinned input {pin.node_id}.{pin.key} is flagged trusted but has no value",
                target=FindingTarget(file=GOAL_FILE, node_id=pin.node_id, key=pin.key),
            )


@dataclass(frozen=True)
class TemplateNode:
    inputs: dict[str, Any]
    class_type: str | None


type Template = dict[str, TemplateNode]
"""Node ID to its inputs and class type."""

type SurfaceEntries = list[tuple[str, str, tuple[str, ...]]]
"""Each surface entry as (surface file, node ID, input names), in file order."""


def _unreadable(file: str, message: str) -> Finding:
    return Finding(
        severity="error",
        rule="file_unreadable",
        message=f"{file}: {message}",
        target=FindingTarget(file=file),
    )


def _load_template(target: Path, findings: list[Finding]) -> Template | None:
    try:
        document = json.loads((target / TEMPLATE_FILE).read_bytes())
    except OSError:
        findings.append(_unreadable(TEMPLATE_FILE, "cannot be read"))
        return None
    except ValueError:
        findings.append(_unreadable(TEMPLATE_FILE, "is not valid json"))
        return None
    if not isinstance(document, dict):
        findings.append(_unreadable(TEMPLATE_FILE, "must be a json object"))
        return None
    template: Template = {}
    for node_id, node in document.items():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict):
            findings.append(_unreadable(TEMPLATE_FILE, f"node {node_id!r} has no inputs mapping"))
            return None
        class_type = node.get("class_type")
        template[node_id] = TemplateNode(
            inputs, class_type if isinstance(class_type, str) else None
        )
    return template


def read_template(target: Path) -> Template | None:
    """The target's template, or None when it cannot be read (check_target reports why)."""
    return _load_template(target, [])


def _load_surfaces(target: Path, findings: list[Finding]) -> SurfaceEntries | None:
    """Every surface entry, or None when any surface file is unreadable."""
    directory = target / SURFACES_DIR
    entries: SurfaceEntries = []
    readable = True
    for path in sorted(directory.glob("*.yaml")):
        file = f"{SURFACES_DIR}/{path.name}"
        try:
            document = read_mapping(path, "invalid_template", file)
        except ComfyOptError as error:
            findings.append(_unreadable(file, error.message.removeprefix(f"{file}: ")))
            readable = False
            continue
        if not all(isinstance(inputs, Mapping) for inputs in document.values()):
            findings.append(_unreadable(file, "must map node IDs to mappings of inputs"))
            readable = False
            continue
        entries.extend(
            (file, str(node_id), tuple(str(name) for name in inputs))
            for node_id, inputs in document.items()
        )
    return entries if readable else None


def _check_surfaces(template: Template, surfaces: SurfaceEntries) -> Iterator[Finding]:
    surfaced: set[tuple[str, str]] = set()
    for file, node_id, names in surfaces:
        node = template.get(node_id)
        if node is None:
            yield Finding(
                severity="error",
                rule="surface_node_unknown",
                message=f"{file} names node {node_id}, which the template lacks",
                target=FindingTarget(file=file, node_id=node_id),
            )
            continue
        inputs = node.inputs
        for name in names:
            if name not in inputs or is_connection(inputs[name]):
                yield Finding(
                    severity="error",
                    rule="surface_key_unknown",
                    message=f"{file} names {node_id}.{name}, which is not a value input",
                    target=FindingTarget(file=file, node_id=node_id, key=name),
                )
            else:
                surfaced.add((node_id, name))
    for node_id, node in template.items():
        for name, value in node.inputs.items():
            if not is_connection(value) and (node_id, name) not in surfaced:
                yield Finding(
                    severity="error",
                    rule="template_input_unsurfaced",
                    message=f"template input {node_id}.{name} appears in no surface file",
                    target=FindingTarget(file=TEMPLATE_FILE, node_id=node_id, key=name),
                )


def _check_reference(
    template: Template,
    file: str,
    node_id: str,
    key: str,
    node_rule: Rule,
    key_rule: Rule,
    kind: str,
) -> Iterator[Finding]:
    node = template.get(node_id)
    if node is None:
        yield Finding(
            severity="error",
            rule=node_rule,
            message=f"{kind} {node_id}.{key} names node {node_id}, which the template lacks",
            target=FindingTarget(file=file, node_id=node_id, key=key),
        )
    elif key not in node.inputs:
        yield Finding(
            severity="error",
            rule=key_rule,
            message=f"{kind} {node_id}.{key} names input {key!r}, which node {node_id} lacks",
            target=FindingTarget(file=file, node_id=node_id, key=key),
        )


def _check_freezes(template: Template, policy: Policy) -> Iterator[Finding]:
    for freeze in policy.freezes:
        yield from _check_reference(
            template,
            POLICY_FILE,
            freeze.node_id,
            freeze.key,
            "freeze_node_unknown",
            "freeze_key_unknown",
            "freeze",
        )


def _check_pins(template: Template, goal: GoalPartition) -> Iterator[Finding]:
    for pin in goal.goal.pinned_inputs:
        yield from _check_reference(
            template,
            GOAL_FILE,
            pin.node_id,
            pin.key,
            "pin_node_unknown",
            "pin_key_unknown",
            "pin",
        )


def _check_slot_nodes(template: Template, slots: tuple[InputSlot, ...]) -> Iterator[Finding]:
    for slot in slots:
        target = FindingTarget(file=GOAL_FILE, node_id=slot.node_id)
        node = template.get(slot.node_id)
        if node is None:
            yield Finding(
                severity="error",
                rule="slot_node_unknown",
                message=(
                    f"input slot {slot.name!r} names node {slot.node_id}, "
                    "which the template lacks"
                ),
                target=target,
            )
        elif node.class_type not in IMAGE_LOADER_CLASSES:
            yield Finding(
                severity="error",
                rule="slot_node_not_image_loader",
                message=(
                    f"input slot {slot.name!r} names node {slot.node_id}, "
                    "which is not an image loader"
                ),
                target=target,
            )


def _compare_bindings(
    target: Path, slots: tuple[InputSlot, ...], bindings: Bindings
) -> Iterator[Finding]:
    bound = {binding.slot for binding in bindings.entries}
    declared = {slot.name for slot in slots}
    for slot in slots:
        if slot.name not in bound:
            yield Finding(
                severity="error",
                rule="slot_unbound",
                message=f"input slot {slot.name!r} has no binding in {BINDINGS_FILE}",
                target=FindingTarget(file=GOAL_FILE, node_id=slot.node_id),
            )
    for binding in bindings.entries:
        if binding.slot not in declared:
            yield Finding(
                severity="error",
                rule="binding_slot_unknown",
                message=(
                    f"{BINDINGS_FILE} binds slot {binding.slot!r}, "
                    f"which {GOAL_FILE} does not declare"
                ),
                target=FindingTarget(file=BINDINGS_FILE),
            )
        if not image_exists(target, binding.image):
            yield Finding(
                severity="error",
                rule="binding_image_missing",
                message=f"slot {binding.slot!r} is bound to {binding.image}, which does not exist",
                target=FindingTarget(file=binding.image),
            )
