"""Real image bytes for tests that decode what a run retained."""

from __future__ import annotations

import io

from PIL import Image


def png_bytes(
    width: int = 8, height: int = 4, colour: tuple[int, int, int] = (200, 30, 30)
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format="PNG")
    return buffer.getvalue()


def truncated_png() -> bytes:
    """A PNG cut off mid-stream: it has a valid header and does not decode."""
    whole = png_bytes(64, 64)
    return whole[: len(whole) // 2]
