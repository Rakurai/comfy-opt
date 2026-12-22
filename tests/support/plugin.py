"""Helpers for tests that call the domain plugin's hooks directly.

The design baseline imports modules that do not exist yet, so each such import carries a scoped
`import-not-found` ignore. The task that creates the module removes its ignore.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from clo.models.plugin import CheckContext  # type: ignore[import-not-found]

from tests.support.ui import FIXTURES


def make_plugin() -> Any:
    from comfy_opt.plugin import ComfyOptPlugin  # type: ignore[import-untyped]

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


def check_context(
    project: Path, parent: Path, *, environment: dict[str, str] | None = None, **settings: Any
) -> Any:
    return CheckContext(
        project_dir=project, parent_dir=parent, settings=settings, environment=environment or {}
    )
