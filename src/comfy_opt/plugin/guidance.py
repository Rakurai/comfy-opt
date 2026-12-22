"""Base guidance text per role, held as markdown beside the package skills."""

from __future__ import annotations

from pathlib import Path
from typing import get_args

from clo.models.plugin import Role

SKILLS = Path(__file__).resolve().parent.parent / "skills" / "plugin"
ROLES: tuple[str, ...] = get_args(Role)


def base_guidance(role: Role) -> str:
    """The role's text, plain with no persona."""
    if role not in ROLES:
        raise ValueError(f"no guidance for role {role!r}")
    return (SKILLS / f"{role}.md").read_text(encoding="utf-8")
