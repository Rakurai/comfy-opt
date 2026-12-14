"""The optimus `PlatformAdapter` for ComfyUI targets; the only module that imports optimus.

Optimus finds this class through the `clo.platforms` entry point. Only the scaffold check is
implemented; the execution hooks fail with `run_not_available` until the run path exists.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import NoReturn, Protocol

from clo.adapters.base_adapter import BasePlatformAdapter
from clo.models.evaluation import EvaluationResult, ExecutionConfig, RunnerOutput, ValidationError
from clo.models.manifest import Manifest

from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.platform_schemas import PlatformConfig, PlatformPolicy
from comfy_opt.core.scaffold_check import check_scaffold

DEFAULT_COMFYUI_URL = "http://localhost:8188"


class ModelSource(Protocol):
    """What the scaffold check asks of ComfyUI: a reachability probe and the installed models."""

    def check_reachable(self) -> None: ...

    def installed_models(self) -> InstalledModels: ...


Connect = Callable[[str], AbstractContextManager[ModelSource]]


def connect_comfy(url: str) -> AbstractContextManager[ModelSource]:
    """Open the facade against `url`; closing the context closes the session."""
    return ComfyClient.connect(url)


def _run_not_available() -> NoReturn:
    raise ComfyOptError("run_not_available", "running a target is not available yet")


class ComfyOptPlatformAdapter(BasePlatformAdapter):
    platform_config_schema = PlatformConfig
    platform_policy_schema = PlatformPolicy

    def __init__(self, connect: Connect | None = None) -> None:
        super().__init__()
        self._connect: Connect = connect if connect is not None else connect_comfy

    def scaffold_check(self, plugin_dir: Path, manifest: Manifest) -> list[ValidationError]:
        config = PlatformConfig.model_validate(manifest.platform_config or {})
        url = config.comfyui_url or os.environ.get("COMFYUI_URL") or DEFAULT_COMFYUI_URL
        try:
            with self._connect(url) as source:
                source.check_reachable()
                installed = source.installed_models()
        except ComfyOptError as error:
            message = (
                f"ComfyUI is unreachable at {url}: {error.message}"
                if error.code == "comfy_unreachable"
                else f"ComfyUI at {url}: {error.message}"
            )
            return [ValidationError(message=message, category=error.code)]
        return [
            ValidationError(
                path=finding.target.file or "", message=finding.message, category=finding.rule
            )
            for finding in check_scaffold(plugin_dir, installed)
            if finding.severity == "error"
        ]

    def run(self, plugin_dir: Path, manifest: Manifest, config: ExecutionConfig) -> RunnerOutput:
        _run_not_available()

    def has_comparable_output(self, output: RunnerOutput) -> bool:
        _run_not_available()

    def evaluate(
        self, output: RunnerOutput, plugin_dir: Path, manifest: Manifest
    ) -> EvaluationResult:
        _run_not_available()
