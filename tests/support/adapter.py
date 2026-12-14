"""Helpers for tests that drive the adapter through optimus's own loaders and CLI."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from comfy_opt.core.errors import ComfyOptError


def make_adapter(connect: Any = None) -> Any:
    from comfy_opt.adapter import ComfyOptPlatformAdapter

    return ComfyOptPlatformAdapter(connect=connect)


def optimus_context(target: Path) -> Any:
    """The manifest and policy exactly as optimus's own loaders read them from `target`."""
    from clo.core.plugin_context import PluginContext

    return PluginContext.load(target)


def tree_snapshot(target: Path) -> dict[str, str]:
    """Every file under `target` by relative path with a content hash."""
    return {
        str(path.relative_to(target)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(target.rglob("*"))
        if path.is_file()
    }


def assert_run_not_available(error: BaseException | None) -> None:
    assert isinstance(error, ComfyOptError), error
    assert error.code == "run_not_available"
