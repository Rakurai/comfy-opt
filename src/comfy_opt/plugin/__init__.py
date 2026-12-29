"""The comfy-opt domain plugin for Optimus."""

from __future__ import annotations

import json
from collections.abc import Sequence
from importlib import metadata

from clo.models.plugin import (
    CheckContext,
    DomainDescription,
    GuidanceContext,
    Identity,
    InputDeclaration,
    Objection,
    Observation,
    ObservationRequest,
    Role,
)

from comfy_opt.plugin.catalog import describe_measurements, describe_row_kinds
from comfy_opt.plugin.check import check_candidate
from comfy_opt.plugin.observe import observe_run
from comfy_opt.plugin.responsibilities import equipment, guidance_text
from comfy_opt.plugin.settings import Configuration, ExecutionControls, PluginSettings

PACKAGE = "comfy-opt"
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


class ComfyOptPlugin:
    """Optimus's domain plugin for ComfyUI image workflows."""

    def describe(self) -> DomainDescription:
        return DomainDescription(
            identity=Identity(plugin=PACKAGE, revision=_revision()),
            artifact="workflow.json",
            surface=["workflow.json"],
            inputs=[
                InputDeclaration(
                    name="images",
                    kind="file",
                    multiple=True,
                    media_types=IMAGE_MEDIA_TYPES,
                    required=False,
                ),
                InputDeclaration(
                    name="ui_export",
                    kind="file",
                    destination="ui-export/workflow.json",
                    media_types=["application/json"],
                    required=False,
                ),
            ],
            environment=[],
            configuration=Configuration.model_json_schema(),
            row_kinds=describe_row_kinds(),
            measurements=describe_measurements(),
            execution_controls=ExecutionControls.model_json_schema(),
            sampling="seeded",
            execution="agent",
            equipment=equipment(),
        )

    def guidance(self, role: Role, context: GuidanceContext) -> str:
        settings = PluginSettings.model_validate(context.settings)
        return guidance_text(role, settings, context.inputs.get("images"))

    def observe(self, request: ObservationRequest) -> Sequence[Observation]:
        return observe_run(request, self.describe().identity)

    def check(self, diff: str, context: CheckContext) -> Sequence[Objection]:
        return check_candidate(context)
