"""Shared inputs for the live smoke tests, all from the engineer's environment."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest


def comfyui_url() -> str:
    return os.environ.get("COMFYUI_URL", "http://localhost:8188")


def smoke_workflow() -> dict[str, Any]:
    """The engineer's small image workflow, UI format, named by `COMFY_OPT_SMOKE_WORKFLOW`."""
    path = os.environ.get("COMFY_OPT_SMOKE_WORKFLOW")
    if not path:
        pytest.fail("Set COMFY_OPT_SMOKE_WORKFLOW to a UI-format workflow file")
    loaded: dict[str, Any] = json.loads(Path(path).read_text())
    return loaded


def write_report(name: str, report: dict[str, Any]) -> None:
    """Write `report` under `COMFY_OPT_SMOKE_REPORT_DIR` so its result can be recorded in the
    primer; the directory must be set so a live run is never left without a record."""
    directory = os.environ.get("COMFY_OPT_SMOKE_REPORT_DIR")
    if not directory:
        pytest.fail("Set COMFY_OPT_SMOKE_REPORT_DIR to a directory for the run's report")
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_text(json.dumps(report, indent=2) + "\n")
