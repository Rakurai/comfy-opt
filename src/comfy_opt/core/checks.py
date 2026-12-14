"""Import-time checks over a target's files, reported as findings."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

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
    raise NotImplementedError
