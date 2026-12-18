"""Import-time checks over a target's files, reported as findings."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Literal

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
from comfy_opt.core.goal import GOAL_FILE, Goal, InputSlot, PinnedInput
from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.policy import POLICY_FILE, WEIGHTED_BLEND, Policy, load_policy
from comfy_opt.core.template import SURFACES_DIR, TEMPLATE_FILE, read_template
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.workflow_inputs import (
    WORKFLOW_INPUTS_FILE,
    WorkflowInputs,
    read_declarations,
)
from comfy_opt.core.yaml_mapping import read_mapping

type Severity = Literal["error"]
type Rule = Literal[
    "goal_invalid",
    "workflow_inputs_invalid",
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
    declared = _load_declarations(target, findings) if goal is not None else None
    policy = _load_policy(target, findings)
    if policy is not None and goal is not None:
        findings.extend(_check_primary_metric(policy, goal))
    template = _load_template(target, findings)
    surfaces = _load_surfaces(target, findings)
    if template is not None:
        if surfaces is not None:
            findings.extend(_check_surfaces(template, surfaces))
        if policy is not None:
            findings.extend(_check_freezes(template, policy))
        if goal is not None and declared is not None:
            findings.extend(_check_pins(template, declared.pins, _source(goal.pinned_inputs)))
            findings.extend(
                _check_slot_nodes(template, declared.slots, _source(goal.input_slots))
            )
    if goal is not None and declared is not None:
        findings.extend(
            check_bindings(target, declared.slots, declared_in=_source(goal.input_slots))
        )
    return tuple(findings)


def _source(goal_entries: tuple[object, ...]) -> str:
    """The file that supplies a kind of declaration: the goal when it lists any, else the inputs
    file (a kind both declare is refused before this point)."""
    return GOAL_FILE if goal_entries else WORKFLOW_INPUTS_FILE


def check_bindings(
    target: Path, slots: tuple[InputSlot, ...], *, declared_in: str = GOAL_FILE
) -> tuple[Finding, ...]:
    """Load `bindings.yaml` under `target` against the declared slots and the files on disk.

    `declared_in` names the file the slots come from, for the findings that point at it.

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
    return tuple(_compare_bindings(target, slots, bindings, declared_in))


def _load_goal(target: Path, findings: list[Finding]) -> Goal | None:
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


def _load_declarations(target: Path, findings: list[Finding]) -> WorkflowInputs | None:
    """The slots and pins the workflow files declare, read as every other consumer reads them."""
    try:
        return read_declarations(target)
    except ComfyOptError as error:
        file = error.details.get("file")
        findings.append(
            Finding(
                severity="error",
                rule="workflow_inputs_invalid",
                message=error.message,
                target=FindingTarget(file=file if isinstance(file, str) else WORKFLOW_INPUTS_FILE),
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


def _check_primary_metric(policy: Policy, goal: Goal) -> Iterator[Finding]:
    declared = {axis.name for axis in goal.axes}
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


type Template = ApiWorkflow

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
        return read_template(target)
    except ComfyOptError as error:
        findings.append(Finding(
            severity="error",
            rule="file_unreadable",
            message=error.message,
            target=FindingTarget(file=TEMPLATE_FILE),
        ))
        return None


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
        inputs = node["inputs"]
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
        for name, value in node["inputs"].items():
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
    elif key not in node["inputs"]:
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


def _check_pins(
    template: Template, pins: tuple[PinnedInput, ...], file: str
) -> Iterator[Finding]:
    for pin in pins:
        yield from _check_reference(
            template,
            file,
            pin.node_id,
            pin.key,
            "pin_node_unknown",
            "pin_key_unknown",
            "pin",
        )


def _check_slot_nodes(
    template: Template, slots: tuple[InputSlot, ...], file: str
) -> Iterator[Finding]:
    for slot in slots:
        target = FindingTarget(file=file, node_id=slot.node_id)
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
        elif node.get("class_type") not in IMAGE_LOADER_CLASSES:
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
    target: Path, slots: tuple[InputSlot, ...], bindings: Bindings, declared_in: str
) -> Iterator[Finding]:
    bound = {binding.slot for binding in bindings.entries}
    declared = {slot.name for slot in slots}
    for slot in slots:
        if slot.name not in bound:
            yield Finding(
                severity="error",
                rule="slot_unbound",
                message=f"input slot {slot.name!r} has no binding in {BINDINGS_FILE}",
                target=FindingTarget(file=declared_in, node_id=slot.node_id),
            )
    for binding in bindings.entries:
        if binding.slot not in declared:
            yield Finding(
                severity="error",
                rule="binding_slot_unknown",
                message=(
                    f"{BINDINGS_FILE} binds slot {binding.slot!r}, "
                    f"which {declared_in} does not declare"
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
