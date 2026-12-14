"""Reference bindings: the file that maps each declared input slot to a reference image."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.yaml_mapping import read_mapping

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


_ENTRY_KEYS = frozenset({"slot", "image", "purpose"})


def _invalid(message: str) -> ComfyOptError:
    return ComfyOptError("invalid_bindings", f"{BINDINGS_FILE}: {message}", {"file": BINDINGS_FILE})


def _image_path_ok(image: str) -> bool:
    path = PurePosixPath(image)
    return (
        not path.is_absolute()
        and len(path.parts) >= 2
        and path.parts[0] == INPUT_DIR
        and ".." not in path.parts
    )


def _parse_entry(index: int, raw: Any) -> Binding:
    if not isinstance(raw, Mapping):
        raise _invalid(f"entry #{index} must be a mapping")
    keys = set(raw)
    if keys != _ENTRY_KEYS:
        raise _invalid(f"entry #{index} must have exactly slot, image and purpose")
    for key in ("slot", "image", "purpose"):
        value = raw[key]
        if not isinstance(value, str) or not value:
            raise _invalid(f"entry #{index}: {key} must be a non-empty string")
    if not _image_path_ok(raw["image"]):
        raise _invalid(f"entry #{index}: image must be a path under {INPUT_DIR}/")
    return Binding(slot=raw["slot"], image=raw["image"], purpose=raw["purpose"])


def parse_bindings(document: Mapping[str, Any]) -> Bindings:
    """Validate a parsed `bindings.yaml`; a malformed entry raises `invalid_bindings`."""
    if not isinstance(document, Mapping):
        raise _invalid("must be a mapping")
    for key in document:
        if key != "bindings":
            raise _invalid(f"unknown key {key!r}")
    raw_entries = document.get("bindings")
    if not isinstance(raw_entries, list):
        raise _invalid("bindings must be a list")
    entries = tuple(_parse_entry(index, raw) for index, raw in enumerate(raw_entries))
    seen: set[str] = set()
    for entry in entries:
        if entry.slot in seen:
            raise _invalid(f"slot {entry.slot!r} is bound more than once")
        seen.add(entry.slot)
    return Bindings(entries=entries)


def load_bindings(directory: Path) -> Bindings:
    """Read and validate `bindings.yaml` under `directory`; an absent file means no bindings."""
    path = directory / BINDINGS_FILE
    if not path.exists():
        return Bindings()
    return parse_bindings(read_mapping(path, "invalid_bindings", BINDINGS_FILE))


def image_exists(directory: Path, image: str) -> bool:
    """Whether `image` resolves to a regular file inside the `input/` directory of `directory`."""
    root = (directory / INPUT_DIR).resolve()
    resolved = (directory / image).resolve()
    return resolved.is_relative_to(root) and resolved.is_file()
