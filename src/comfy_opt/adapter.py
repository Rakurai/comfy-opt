"""The optimus `PlatformAdapter` for ComfyUI targets; the only module that imports optimus.

Optimus finds this class through the `clo.platforms` entry point. The scaffold check and the
standalone evaluation (`clo evaluate`, which passes no output directory) are implemented; a run
with an output directory is the iteration path and fails with `run_not_available`. The adapter
is thin wiring over the plugin runner and evaluator.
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
from comfy_opt.core.run_files import RunDirectory, mint_run_id, validate_run_id
from comfy_opt.core.run_record import RunEvidence
from comfy_opt.core.scaffold_check import check_scaffold
from comfy_opt.evaluator import evaluate_run
from comfy_opt.runner import RunSource, run_evaluation

DEFAULT_COMFYUI_URL = "http://localhost:8188"
DEFAULT_OUTPUT_ROOT = "output"
RUN_ID_ENV = "COMFY_OPT_RUN_ID"


class ComfySource(RunSource, Protocol):
    """What the scaffold check and the run ask of ComfyUI: the runner's calls and the models."""

    def installed_models(self) -> InstalledModels: ...


Connect = Callable[[str], AbstractContextManager[ComfySource]]


def connect_comfy(url: str) -> AbstractContextManager[ComfySource]:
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

    def _url(self, config: PlatformConfig) -> str:
        return config.comfyui_url or os.environ.get("COMFYUI_URL") or DEFAULT_COMFYUI_URL

    def scaffold_check(self, plugin_dir: Path, manifest: Manifest) -> list[ValidationError]:
        config = PlatformConfig.model_validate(manifest.platform_config or {})
        url = self._url(config)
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
        if config.output_dir is not None:
            _run_not_available()
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        run_id = validate_run_id(os.environ.get(RUN_ID_ENV) or mint_run_id())
        root = plugin_dir / (platform.output_root or DEFAULT_OUTPUT_ROOT)
        run_dir = RunDirectory.create(root, run_id)
        with self._connect(self._url(platform)) as source:
            evidence = run_evaluation(
                plugin_dir, source, run_dir, timeout_s=float(platform.run_timeout_s)
            )
        return RunnerOutput(
            exit_code=0 if evidence.failure is None else 1,
            stdout=evidence.logs,
            stderr=None,
            artifacts=evidence.to_artifacts(),
        )

    def has_comparable_output(self, output: RunnerOutput) -> bool:
        return _evidence(output).comparable

    def evaluate(
        self, output: RunnerOutput, plugin_dir: Path, manifest: Manifest
    ) -> EvaluationResult:
        result = evaluate_run(plugin_dir, _evidence(output))
        return EvaluationResult(
            aggregate_metrics=result.aggregate_metrics,
            evaluator_version=result.manifest.evaluator.version,
            details=dict(result.details),
        )


def _evidence(output: RunnerOutput) -> RunEvidence:
    return RunEvidence.from_artifacts(output.artifacts, output.stdout)
