"""File checks over a project, reported as findings."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.policy import POLICY_FILE, Policy, load_policy
from comfy_opt.core.workflow_file import WORKFLOW_FILE, read_workflow
from comfy_opt.core.workflow_format import ApiWorkflow

type Severity = Literal["error"]
type Rule = Literal[
    "file_unreadable",
    "freeze_node_unknown",
    "freeze_key_unknown",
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


def check_target(project: Path) -> tuple[Finding, ...]:
    """Every file check on `project`: an unreadable workflow, and each freeze that names a node or
    input the workflow lacks.

    Reads files only and never raises for their content. A malformed policy draws no finding here:
    optimus validates it, and the freezes it cannot read are not checked.
    """
    try:
        workflow = read_workflow(project)
    except ComfyOptError as error:
        return (
            Finding(
                severity="error",
                rule="file_unreadable",
                message=error.message,
                target=FindingTarget(file=WORKFLOW_FILE),
            ),
        )
    try:
        policy = load_policy(project)
    except ComfyOptError:
        return ()
    return tuple(_check_freezes(workflow, policy))


def _check_freezes(workflow: ApiWorkflow, policy: Policy) -> Iterator[Finding]:
    for freeze in policy.freezes:
        node = workflow.get(freeze.node_id)
        target = FindingTarget(file=POLICY_FILE, node_id=freeze.node_id, key=freeze.key)
        if node is None:
            message = (
                f"freeze {freeze.node_id}.{freeze.key} names node {freeze.node_id}, "
                "which the workflow lacks"
            )
            yield Finding(
                severity="error", rule="freeze_node_unknown", message=message, target=target
            )
        elif freeze.key not in node["inputs"]:
            message = (
                f"freeze {freeze.node_id}.{freeze.key} names input {freeze.key!r}, "
                f"which node {freeze.node_id} lacks"
            )
            yield Finding(
                severity="error", rule="freeze_key_unknown", message=message, target=target
            )
