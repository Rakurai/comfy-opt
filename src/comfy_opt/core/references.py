"""Which reference images a run uploads: declared slots joined to their bindings."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict


class ReferencePlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    slot: str
    node_id: str
    image: str
    path: Path
    sha256: str


def plan_references(target: Path) -> tuple[ReferencePlan, ...]:
    """One plan per declared slot that has a binding, in slot declaration order.

    No bindings file, or no slots, plans nothing. A binding whose file is missing, or that names
    an undeclared slot, raises `invalid_bindings` naming the slot and path (never the purpose).
    """
    raise NotImplementedError
