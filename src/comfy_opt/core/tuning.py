"""Which template parameters stay tunable once goal pins and policy freezes are applied."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.policy import FreezeEntry

type Hold = Literal["pin", "freeze"]


@dataclass(frozen=True)
class Tunability:
    _tunable: frozenset[tuple[str, str]]
    _holds: Mapping[tuple[str, str], Hold]

    def is_tunable(self, node_id: str, key: str) -> bool:
        """True for a surfaced value input of the template that no pin or freeze holds."""
        raise NotImplementedError

    def held_by(self, node_id: str, key: str) -> Hold | None:
        """The pin or freeze holding the key, whether or not the template has it."""
        raise NotImplementedError


def resolve_tunability(
    template: Mapping[str, Any],
    pins: Collection[PinnedInput],
    freezes: Collection[FreezeEntry],
) -> Tunability:
    raise NotImplementedError
