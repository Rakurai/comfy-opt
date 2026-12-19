"""Which reference images a run uploads: declared slots joined to their bindings."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.bindings import image_exists, load_bindings
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_inputs import read_declarations


class ReferencePlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    slot: str
    node_id: str
    image: str
    path: Path
    content: bytes
    """The bytes `sha256` identifies, read once: a run uploads these, never the file again."""
    sha256: str


def plan_references(target: Path) -> tuple[ReferencePlan, ...]:
    """One plan per declared slot that has a binding, in slot declaration order.

    No bindings file, or no slots, plans nothing. A binding whose file is missing, or that names
    an undeclared slot, raises `invalid_bindings` naming the slot and path (never the purpose).
    """
    bindings = load_bindings(target)
    slots = read_declarations(target).slots
    declared = {slot.name for slot in slots}
    for entry in bindings.entries:
        if entry.slot not in declared:
            raise ComfyOptError(
                "invalid_bindings",
                f"binding for slot {entry.slot!r} names no declared input slot",
                {"slot": entry.slot},
            )
    by_slot = {entry.slot: entry for entry in bindings.entries}
    plans: list[ReferencePlan] = []
    for slot in slots:
        bound = by_slot.get(slot.name)
        if bound is None:
            continue
        entry = bound
        if not image_exists(target, entry.image):
            raise ComfyOptError(
                "invalid_bindings",
                f"slot {entry.slot!r}: image {entry.image} does not exist",
                {"slot": entry.slot, "image": entry.image},
            )
        path = target / entry.image
        content = path.read_bytes()
        plans.append(
            ReferencePlan(
                slot=slot.name,
                node_id=slot.node_id,
                image=entry.image,
                path=path,
                content=content,
                sha256=hashlib.sha256(content).hexdigest(),
            )
        )
    return tuple(plans)
