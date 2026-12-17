"""Output-check names: the closed check-kind vocabulary and the one place a name is derived."""

from __future__ import annotations

import re
from typing import Literal

type CheckKind = Literal["required", "forbidden"]

CHECK_KINDS: tuple[CheckKind, ...] = ("required", "forbidden")

# Unicode-aware, so a normalized name always matches optimus's `^[\w.\-]+$`.
_OUTSIDE_NAME = re.compile(r"[^\w.\-]+")


def check_name(kind: CheckKind, element: str) -> str:
    """Name the check for `element`: `<kind>.<element>` with each run of other characters as `_`."""
    return f"{kind}.{_OUTSIDE_NAME.sub('_', element)}"
