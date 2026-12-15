"""The skills an agent may use, checked against the facade's classified operations (R4).

Agents receive no read capabilities in this feature, so the registry is empty. A later skill is
added here and must wrap only operations that read.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from comfy_opt.comfy_client import Operation


@dataclass(frozen=True)
class AgentSkill:
    """A named capability an agent may use, wrapping facade operations by method name."""

    name: str
    operations: tuple[str, ...]


AGENT_SKILLS: tuple[AgentSkill, ...] = ()


def skill_violations(skills: Iterable[AgentSkill], operations: Sequence[Operation]) -> list[str]:
    """One message per skill operation that is unknown to the facade or does not only read."""
    effects = {op.method: op.effect for op in operations}
    violations: list[str] = []
    for skill in skills:
        for method in skill.operations:
            if method not in effects:
                violations.append(
                    f"skill {skill.name!r} wraps {method!r}, which is not a facade operation"
                )
            elif effects[method] != "read":
                violations.append(
                    f"skill {skill.name!r} wraps {method!r}, which has effect {effects[method]!r}"
                )
    return violations
