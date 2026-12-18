"""The optimus `PlatformAdapter` for ComfyUI targets; the only module that imports optimus.

Optimus finds this class through the `clo.platforms` entry point. The scaffold check and the
standalone evaluation (`clo evaluate`, which passes no output directory) and the iteration path
(a run with an output directory, `clo optimize`) are implemented. The adapter is thin wiring
over the plugin runner and evaluator. The first iteration-path run of an instance is the chain
start: it makes the chain-start checks and raises when ComfyUI is unreachable. Optimus deep-copies
the adapter before each iteration, so state set in the baseline persists and state set in an
iteration is lost.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

import httpx
from clo.adapters.base_adapter import BasePlatformAdapter
from clo.models.evaluation import EvaluationResult, ExecutionConfig, RunnerOutput, ValidationError
from clo.models.manifest import Manifest

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError
from comfy_opt.core.chain_start import check_chain_start
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.platform_schemas import PlatformConfig, PlatformPolicy
from comfy_opt.core.result_mapping import map_evaluation, replica_count
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import AnalystSkipped, RunEvidence
from comfy_opt.core.scaffold_check import check_scaffold
from comfy_opt.core.seeds import STANDALONE_RUN_IDENTITY, chain_seed
from comfy_opt.evaluator import MediaCritic, evaluate_run
from comfy_opt.runner import ReplicaSettings, RunSource, run_evaluation
from comfy_opt.standalone_run import claim_standalone_run, output_root, select_analyst

DEFAULT_COMFYUI_URL = "http://localhost:8188"


class ComfySource(RunSource, Protocol):
    """What the scaffold check and the run ask of ComfyUI: the runner's calls and the models."""

    def installed_models(self) -> InstalledModels: ...


Connect = Callable[[str], AbstractContextManager[ComfySource]]


def connect_comfy(url: str) -> AbstractContextManager[ComfySource]:
    """Open the facade against `url`; closing the context closes the session."""
    return ComfyClient.connect(url)


class ComfyOptPlatformAdapter(BasePlatformAdapter):
    platform_config_schema = PlatformConfig
    platform_policy_schema = PlatformPolicy

    def __init__(self, connect: Connect | None = None) -> None:
        super().__init__()
        self._connect: Connect = connect if connect is not None else connect_comfy
        self._chain_started = False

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
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        if config.output_dir is None:
            run_dir = claim_standalone_run(plugin_dir, platform)
            return self._run(
                plugin_dir, platform, run_dir, STANDALONE_RUN_IDENTITY, raise_unreachable=True
            )
        chain_start = not self._chain_started
        self._chain_started = True
        if chain_start:
            check_chain_start(plugin_dir, config.output_dir)
        run_dir = RunDirectory.claim(config.output_dir)
        return self._run(
            plugin_dir, platform, run_dir, config.output_dir.name, raise_unreachable=chain_start
        )

    def _run(
        self,
        plugin_dir: Path,
        platform: PlatformConfig,
        run_dir: RunDirectory,
        run_identity: str,
        *,
        raise_unreachable: bool,
    ) -> RunnerOutput:
        url = self._url(platform)
        settings = ReplicaSettings(
            count=platform.seed_replicas,
            chain_seed=_chain_seed(plugin_dir, platform.chain_seed),
            run_identity=run_identity,
        )
        with self._connect(url) as source:
            try:
                evidence = run_evaluation(
                    plugin_dir,
                    source,
                    run_dir,
                    settings,
                    timeout_s=float(platform.run_timeout_s),
                    raise_when_unreachable=raise_unreachable,
                )
            except ComfyUnreachableError as error:
                if not raise_unreachable:
                    raise
                raise ComfyUnreachableError(
                    f"ComfyUI is unreachable at {url}: {error.message}", error.details
                ) from error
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
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        evidence = _evidence(output)
        client: httpx.Client | None = None
        try:
            analyst: MediaCritic | AnalystSkipped
            analyst, client = select_analyst(platform)
            result = evaluate_run(
                plugin_dir,
                evidence,
                analyst,
                bimodality_threshold=platform.bimodality_threshold,
                output_root=output_root(plugin_dir, platform),
            )
        finally:
            if client is not None:
                client.close()
        mapping = map_evaluation(result.manifest, result.evidence_ref)
        metrics = dict(mapping.aggregate_metrics)
        if mapping.constraints:
            statuses = list(mapping.constraints.values())
            metrics["checks.required_failed"] = float(statuses.count("failed"))
            metrics["checks.required_unverified"] = float(statuses.count("unverified"))
        public_details = dict(result.details)
        failure = public_details.get("failure")
        if isinstance(failure, dict):
            public_details["failure"] = {
                key: value for key, value in failure.items() if key != "message"
            }
        return EvaluationResult(
            aggregate_metrics=metrics,
            evaluator_version=mapping.evaluator_version,
            details={
                **public_details,
                "constraints": dict(mapping.constraints),
                "evidence_ref": mapping.evidence_ref,
                "evaluator_version": mapping.evaluator_version,
                "replica_count": replica_count(result.manifest).model_dump(),
            },
        )

    def describe_runner_output(self, output: RunnerOutput) -> str:
        """The failed run as phase, code, message and failed node, then the log capture."""
        evidence = _evidence(output)
        failure = evidence.failure
        lines = ["  failure: none recorded"]
        if failure is not None:
            lines = [
                f"  phase: {failure.phase or '(none: a local fault)'}",
                f"  code: {failure.code or '(none)'}",
                f"  message: {failure.message}",
                f"  failed node: {failure.node_id or '(none)'}",
            ]
        logs = evidence.logs
        lines.append(f"  logs:\n{logs}" if logs else "  logs: none captured for this run")
        return "\n".join(lines)


def _chain_seed(plugin_dir: Path, override: int | None) -> int:
    """The chain seed: the configured override, otherwise derived from the target's first commit."""
    if override is not None:
        return chain_seed("", override)
    command = ["git", "-C", str(plugin_dir), "rev-list", "--max-parents=0", "HEAD"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as error:
        raise ComfyOptError("git_failed", f"git rev-list failed: {error}") from error
    if done.returncode != 0:
        raise ComfyOptError("git_failed", f"git rev-list failed: {done.stderr.strip()}")
    roots = done.stdout.split()
    if not roots:
        raise ComfyOptError("git_failed", "git rev-list found no first commit")
    return chain_seed(roots[-1])


def _evidence(output: RunnerOutput) -> RunEvidence:
    return RunEvidence.from_artifacts(output.artifacts, output.stdout)
