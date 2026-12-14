"""Hash and decode-probe a retained output file."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image
from pydantic import BaseModel, ConfigDict


class ImageProbe(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str | None
    decoded: bool
    width: int | None = None
    height: int | None = None
    error: str | None = None


def probe_image(path: Path) -> ImageProbe:
    """Hash the file's bytes and fully decode it as an image.

    A file that cannot be read has no hash; one that is not a complete image has a hash and
    `decoded` false with an `error`. Never raises for file content.
    """
    try:
        data = path.read_bytes()
    except OSError as error:
        return ImageProbe(sha256=None, decoded=False, error=f"cannot read file: {error}")
    digest = hashlib.sha256(data).hexdigest()
    try:
        with Image.open(path) as image:
            image.load()
            width, height = image.size
    except Exception as error:  # noqa: BLE001 - Pillow raises many types for bad content
        return ImageProbe(sha256=digest, decoded=False, error=f"{type(error).__name__}: {error}")
    return ImageProbe(sha256=digest, decoded=True, width=width, height=height)
