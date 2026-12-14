"""Hash and decode-probe a retained output file."""

from __future__ import annotations

from pathlib import Path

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
    raise NotImplementedError
