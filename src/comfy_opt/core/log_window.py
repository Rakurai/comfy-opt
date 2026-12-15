"""The log capture of one run, found by content around its submission (docs/model.md)."""

from __future__ import annotations

import re

_TIMESTAMPED = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)? - ")


def _final_block(lines: list[str]) -> list[str]:
    """The last timestamped line and the unprefixed lines after it; all lines if none is."""
    for index in range(len(lines) - 1, -1, -1):
        if _TIMESTAMPED.match(lines[index]):
            return lines[index:]
    return lines


def log_window(before: str | None, after: str | None) -> str | None:
    """The lines of `after` written after the final block of `before`.

    `None` when either tail is unavailable. An empty `before`, or a final block not found in
    `after` (the log rolled over or restarted), makes the whole `after` the window.
    """
    if before is None or after is None:
        return None
    if not before.strip():
        return after
    block = _final_block(before.split("\n"))
    lines = after.split("\n")
    width = len(block)
    for start in range(len(lines) - width, -1, -1):
        if lines[start : start + width] == block:
            return "\n".join(lines[start + width :])
    return after
