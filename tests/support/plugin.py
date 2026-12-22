"""Helpers for tests that drive the plugin through its public hooks against a fake facade.

The design baseline for slice 217 imports modules that do not exist yet, so each such import
carries a scoped `import-not-found` ignore. The task that creates the module removes its ignores.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from clo.models.plugin import (
    CheckContext,
    ExecutionRequest,
    ObservationRequest,
    ObservedExecutionRequest,
)

from tests.support.catalogs import catalog, node_spec, t2i_catalog, widget
from tests.support.fakes import Connector
from tests.support.run_source import FakeRunSource
from tests.support.ui import FIXTURES

COMFYUI_URL = "http://comfy.test:8188"
LOAD_IMAGE = node_spec("LoadImage", widget("image"))


def installed_catalog() -> Any:
    """The text-to-image nodes plus `LoadImage`, which a real ComfyUI always has."""
    return catalog(*t2i_catalog().nodes.values(), LOAD_IMAGE)


def workflow_project(root: Path, name: str = "project") -> Path:
    """A project directory holding the text-to-image fixture as `workflow.json`: node 3 is the
    sampler, node 6 the positive prompt and node 9 the only `SaveImage`."""
    project = root / name
    project.mkdir(parents=True)
    (project / "workflow.json").write_bytes((FIXTURES / "t2i_api_expected.json").read_bytes())
    return project


def edit_workflow(project: Path, mutate: Any) -> None:
    path = project / "workflow.json"
    workflow = json.loads(path.read_text())
    mutate(workflow)
    path.write_text(json.dumps(workflow, indent=2) + "\n")


def make_plugin(source: FakeRunSource | None = None, *, fail: Exception | None = None) -> Any:
    """The plugin over a connector that hands out `source` (a fresh fake by default), or fails."""
    from comfy_opt.plugin import ComfyOptPlugin

    connector = Connector(
        source if source is not None else FakeRunSource(catalog=installed_catalog()),
        fail=fail,
    )
    plugin: Any = ComfyOptPlugin(connect=cast(Any, connector))
    plugin.connector = connector
    return plugin


def execution_request(
    project: Path,
    evidence_dir: Path,
    *,
    environment: dict[str, str] | None = None,
    deadline_seconds: float = 120.0,
    first_sample_index: int = 1,
    count: int = 1,
) -> Any:
    return ExecutionRequest(
        project_dir=project,
        evidence_dir=evidence_dir,
        execution_id="exec-1",
        attempt_id="attempt-1",
        rubric=[],
        first_sample_index=first_sample_index,
        count=count,
        deadline_seconds=deadline_seconds,
        environment={"COMFYUI_URL": COMFYUI_URL} if environment is None else environment,
    )


def observation_request(request: Any, result: Any, questions: list[Any] | None = None) -> Any:
    return ObservationRequest(
        request=ObservedExecutionRequest.model_validate(
            request.model_dump(exclude={"environment"})
        ),
        result=result,
        questions=questions or [],
    )


def check_context(project: Path, parent: Path, **settings: Any) -> Any:
    return CheckContext(
        project_dir=project,
        parent_dir=parent,
        settings=settings,
        environment={"COMFYUI_URL": COMFYUI_URL},
    )
