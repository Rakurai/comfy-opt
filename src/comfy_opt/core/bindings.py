"""Reference bindings: the file that maps each declared input slot to a reference image."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

BINDINGS_FILE = "bindings.yaml"
INPUT_DIR = "input"
IMAGE_LOADER_CLASSES = frozenset({"LoadImage", "LoadImageMask"})


class Binding(BaseModel):
    model_config = ConfigDict(frozen=True)

    slot: str
    image: str
    purpose: str


class Bindings(BaseModel):
    model_config = ConfigDict(frozen=True)

    entries: tuple[Binding, ...] = ()


def parse_bindings(document: Mapping[str, Any]) -> Bindings:
    """Validate a parsed `bindings.yaml`; a malformed entry raises `invalid_bindings`."""
    raise NotImplementedError


def load_bindings(directory: Path) -> Bindings:
    """Read and validate `bindings.yaml` under `directory`; an absent file means no bindings."""
    raise NotImplementedError


def image_exists(directory: Path, image: str) -> bool:
    """Whether `image` resolves to a regular file inside the `input/` directory of `directory`."""
    raise NotImplementedError
