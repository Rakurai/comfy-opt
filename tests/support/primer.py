"""The pinned server surface, read from the primer's tool-mapping table.

The table is the independent statement of which tools and actions exist on the pinned release.
Tests derive allowed and retired names from it, so a surface bump is one primer edit and the
tests never hard-code a tool name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).parent.parent.parent
PRIMER = REPO / "docs" / "primer-comfyui-mcp.md"
ADR_0008 = next((REPO / "docs" / "adr").glob("0008-*.md"))

_SPAN = re.compile(r"`([^`]+)`")
_ACTION = re.compile(r'(?:action:)?"(\w+)"')


@dataclass(frozen=True)
class PinnedSurface:
    pairs: frozenset[tuple[str, str]]
    """Every (tool, action) the primer lists as current."""
    tools: frozenset[str]
    retired: frozenset[str]
    """Names the retired column uses that are not a current tool name."""


def read_pinned_surface() -> PinnedSurface:
    text = PRIMER.read_text()
    section = text.split("## Tool mapping for the facade", 1)[1].split("\n## ", 1)[0]
    pairs: set[tuple[str, str]] = set()
    tools: set[str] = set()
    retired: set[str] = set()
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if not line.startswith("|") or len(cells) != 3 or cells[0] in {"Need", "---"}:
            continue
        old, current = _SPAN.findall(cells[1]), _SPAN.findall(cells[2])
        if not old or not current:
            continue
        retired.add(old[0])
        tools.add(current[0])
        pairs.update(
            (current[0], m.group(1))
            for span in current[1:]
            if (m := _ACTION.fullmatch(span)) is not None
        )
    return PinnedSurface(frozenset(pairs), frozenset(tools), frozenset(retired - tools))


def pinned_package() -> str:
    """`comfyui-mcp@x.y.z` as ADR-0008 pins it."""
    match = re.search(r"`(comfyui-mcp@\d+\.\d+\.\d+)`", ADR_0008.read_text())
    assert match is not None, "ADR-0008 no longer names the pinned package"
    return match.group(1)
