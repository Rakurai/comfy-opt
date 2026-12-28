"""Helpers for tests that call the domain plugin's hooks directly."""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from clo.models.plugin import CheckContext

FIXTURES = Path(__file__).parent.parent / "fixtures"
SURFACE: dict[str, Any] = json.loads((FIXTURES / "comfyui_mcp" / "surface-1.3.0.json").read_text())
"""The pinned server's tool and action surface, read from the published package's source."""


def make_plugin() -> Any:
    from comfy_opt.plugin import ComfyOptPlugin

    return ComfyOptPlugin()


def workflow_project(root: Path, name: str) -> Path:
    """A project directory holding the text-to-image fixture as `workflow.json`: node 3 is the
    sampler (seed 156680208700286) and node 9 the only `SaveImage`."""
    project = root / name
    project.mkdir(parents=True)
    (project / "workflow.json").write_bytes((FIXTURES / "t2i_api_expected.json").read_bytes())
    return project


def edit_workflow(project: Path, mutate: Callable[[dict[str, Any]], object]) -> None:
    path = project / "workflow.json"
    workflow = json.loads(path.read_text())
    mutate(workflow)
    path.write_text(json.dumps(workflow, indent=2) + "\n")


def check_context(project: Path, parent: Path, **settings: Any) -> Any:
    return CheckContext(project_dir=project, parent_dir=parent, settings=settings)


def responsibilities() -> Any:
    """The plugin's recorded responsibilities, imported when called so a test that needs a module
    not yet written fails alone."""
    return importlib.import_module("comfy_opt.plugin.responsibilities").RESPONSIBILITIES
