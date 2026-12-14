"""Which template parameters stay tunable once goal pins and policy freezes are applied."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.policy import FreezeEntry

type Hold = Literal["pin", "freeze"]


@dataclass(frozen=True)
class Tunability:
    _tunable: frozenset[tuple[str, str]]
    _holds: Mapping[tuple[str, str], Hold]

    def is_tunable(self, node_id: str, key: str) -> bool:
        """True for a surfaced value input of the template that no pin or freeze holds."""
        return (node_id, key) in self._tunable

    def held_by(self, node_id: str, key: str) -> Hold | None:
        """The pin or freeze holding the key, whether or not the template has it."""
        return self._holds.get((node_id, key))


def resolve_tunability(
    template: Mapping[str, Any],
    pins: Collection[PinnedInput],
    freezes: Collection[FreezeEntry],
) -> Tunability:
    """Apply precedence pin, then freeze, then tunable, at node-and-key granularity."""
    holds: dict[tuple[str, str], Hold] = {}
    for freeze in freezes:
        holds[(freeze.node_id, freeze.key)] = "freeze"
    for pin in pins:
        holds[(pin.node_id, pin.key)] = "pin"

    tunable: set[tuple[str, str]] = set()
    for node_id, node in template.items():
        inputs = node.get("inputs") if isinstance(node, Mapping) else None
        if not isinstance(inputs, Mapping):
            continue
        for key, value in inputs.items():
            if is_connection(value) or (node_id, key) in holds:
                continue
            tunable.add((node_id, key))
    return Tunability(frozenset(tunable), holds)
