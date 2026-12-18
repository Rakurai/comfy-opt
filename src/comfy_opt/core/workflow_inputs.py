"""The reference slots and pinned controls a workflow declares, read apart from any assessment.

`workflow-inputs.yaml` and `goal.yaml` can each declare input slots and pinned inputs, and a
workflow that is only prepared and rendered has no goal. `read_declarations` is the one reader of
the effective declarations of a directory: every consumer that needs slots or pins reads them here,
never from the goal directly. Each kind has one source, named in `slots_file` and `pins_file`; a
kind both files declare is refused.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, InputSlot, PinnedInput, parse_declarations
from comfy_opt.core.goal_files import load_optional_goal
from comfy_opt.core.yaml_mapping import read_mapping

WORKFLOW_INPUTS_FILE = "workflow-inputs.yaml"
_CODE = "invalid_workflow_inputs"
_KEYS = frozenset({"input_slots", "pinned_inputs"})


class WorkflowInputs(BaseModel):
    """The declared input slots and pinned inputs, in declaration order."""

    model_config = ConfigDict(frozen=True)

    slots: tuple[InputSlot, ...] = ()
    pins: tuple[PinnedInput, ...] = ()
    slots_file: str = WORKFLOW_INPUTS_FILE
    """The file that declares `slots`; `workflow-inputs.yaml` when no file declares any."""
    pins_file: str = WORKFLOW_INPUTS_FILE
    """The file that declares `pins`; `workflow-inputs.yaml` when no file declares any."""


def parse_workflow_inputs(document: Mapping[str, Any]) -> WorkflowInputs:
    """Validate a parsed `workflow-inputs.yaml`; any key but the two declarations fails."""
    unknown = sorted(str(key) for key in document if key not in _KEYS)
    if unknown:
        raise ComfyOptError(
            _CODE,
            f"{WORKFLOW_INPUTS_FILE}: unknown keys: {', '.join(unknown)}",
            {"file": WORKFLOW_INPUTS_FILE},
        )
    slots, pins = parse_declarations(document, _CODE, WORKFLOW_INPUTS_FILE)
    return WorkflowInputs(slots=slots, pins=pins)


def load_workflow_inputs(directory: Path) -> WorkflowInputs:
    """The declarations of `workflow-inputs.yaml` under `directory`; no file declares none."""
    path = directory / WORKFLOW_INPUTS_FILE
    if not os.path.lexists(path):
        return WorkflowInputs()
    return parse_workflow_inputs(read_mapping(path, _CODE, WORKFLOW_INPUTS_FILE))


def read_declarations(directory: Path) -> WorkflowInputs:
    """The effective slots and pins of the workflow files under `directory`.

    A missing goal and a missing inputs file each declare nothing, so a workflow with neither is
    valid. One file may supply the slots and the other the pins. A kind that both declare with at
    least one entry raises `invalid_workflow_inputs` naming both files, whether or not the entries
    agree: nothing is merged or chosen. A malformed file raises under its own code.
    """
    declared = load_workflow_inputs(directory)
    goal = load_optional_goal(directory)
    if goal is None:
        return declared
    for kind, mine, theirs in (
        ("input_slots", declared.slots, goal.input_slots),
        ("pinned_inputs", declared.pins, goal.pinned_inputs),
    ):
        if mine and theirs:
            raise ComfyOptError(
                _CODE,
                f"{kind} are declared in both {WORKFLOW_INPUTS_FILE} and {GOAL_FILE}; "
                "keep them in one file",
                {"files": [WORKFLOW_INPUTS_FILE, GOAL_FILE], "kind": kind},
            )
    return WorkflowInputs(
        slots=declared.slots or goal.input_slots,
        pins=declared.pins or goal.pinned_inputs,
        slots_file=GOAL_FILE if goal.input_slots else WORKFLOW_INPUTS_FILE,
        pins_file=GOAL_FILE if goal.pinned_inputs else WORKFLOW_INPUTS_FILE,
    )
