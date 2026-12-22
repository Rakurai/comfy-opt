"""The comfy-opt domain plugin for Optimus."""

from __future__ import annotations

import json
from collections.abc import Sequence
from contextlib import AbstractContextManager
from importlib import metadata

from clo.models.plugin import (
    CheckContext,
    DomainDescription,
    EnvironmentDeclaration,
    ExecutionRequest,
    ExecutionResult,
    GuidanceContext,
    Identity,
    InputDeclaration,
    Objection,
    Observation,
    ObservationRequest,
    Role,
)

from comfy_opt.comfy_client import ComfyClient
from comfy_opt.plugin.check import check_candidate
from comfy_opt.plugin.execute import ComfyFacade, Connect, execute_sample
from comfy_opt.plugin.guidance import base_guidance
from comfy_opt.plugin.measurements import declared_measurements
from comfy_opt.plugin.observe import observe_outputs
from comfy_opt.plugin.settings import PluginSettings

PACKAGE = "comfy-opt"
COMFYUI_URL = "COMFYUI_URL"
DEFAULT_COMFYUI_URL = "http://localhost:8188"
IMAGE_MEDIA_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"]


def _revision() -> str:
    """The installed commit when the package came from a VCS checkout, else its version."""
    distribution = metadata.distribution(PACKAGE)
    direct = distribution.read_text("direct_url.json")
    if direct:
        commit = json.loads(direct).get("vcs_info", {}).get("commit_id")
        if commit:
            return str(commit)
    return distribution.version


def _open_comfy(url: str) -> AbstractContextManager[ComfyFacade]:
    return ComfyClient.connect(url)


class ComfyOptPlugin:
    """Optimus's `DomainPlugin` for ComfyUI image workflows."""

    def __init__(self, connect: Connect = _open_comfy) -> None:
        self._connect = connect

    def describe(self) -> DomainDescription:
        return DomainDescription(
            identity=Identity(plugin=PACKAGE, revision=_revision()),
            surface=["workflow.json"],
            inputs=[
                InputDeclaration(
                    name="images",
                    kind="directory",
                    destination="input",
                    media_types=IMAGE_MEDIA_TYPES,
                    required=False,
                )
            ],
            environment=[
                EnvironmentDeclaration(
                    name=COMFYUI_URL, required=False, hooks=["check", "execute"], secret=False
                )
            ],
            configuration=[PluginSettings.model_json_schema()],
            row_kinds=[],
            measurements=declared_measurements(),
            execution_controls=[],
            sampling="seeded",
        )

    def guidance(self, role: Role, context: GuidanceContext) -> str:
        return base_guidance(role)

    def check(self, diff: str, context: CheckContext) -> Sequence[Objection]:
        return check_candidate(context, self._connect, DEFAULT_COMFYUI_URL, COMFYUI_URL)

    def execute(self, request: ExecutionRequest) -> ExecutionResult:
        return execute_sample(request, self._connect, DEFAULT_COMFYUI_URL, COMFYUI_URL)

    def observe(self, request: ObservationRequest) -> Sequence[Observation]:
        return observe_outputs(request, self.describe().identity)
