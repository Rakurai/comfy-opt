"""Import-time checks over a target's files, reported as findings."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, GoalPartition
from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.policy import POLICY_FILE, WEIGHTED_BLEND, Policy, load_policy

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
    return tuple(findings)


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
