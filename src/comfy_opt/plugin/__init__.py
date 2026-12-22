"""The comfy-opt domain plugin for Optimus."""

from __future__ import annotations

import json
from collections.abc import Sequence
from importlib import metadata

from clo.models.plugin import (
    CheckContext,
    DomainDescription,
    EnvironmentDeclaration,
    Identity,
    InputDeclaration,
    Objection,
)

from comfy_opt.plugin.check import check_candidate
from comfy_opt.plugin.settings import PluginSettings

PACKAGE = "comfy-opt"
COMFYUI_URL = "COMFYUI_URL"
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
            surface=["workflow.json"],
            inputs=[
                InputDeclaration(
                    name="images",
                    kind="directory",
                    destination="input",
                    media_types=IMAGE_MEDIA_TYPES,
                    required=False,
                ),
                InputDeclaration(
                    name="ui_export",
                    kind="file",
                    destination="ui-export",
                    media_types=["application/json"],
                    required=False,
                ),
            ],
            environment=[
                EnvironmentDeclaration(
                    name=COMFYUI_URL, required=False, hooks=["execute"], secret=False
                )
            ],
            configuration=[PluginSettings.model_json_schema()],
            row_kinds=[],
            measurements=[],
            execution_controls=[],
            sampling="single_realization",
        )

    def check(self, diff: str, context: CheckContext) -> Sequence[Objection]:
        return check_candidate(context)
