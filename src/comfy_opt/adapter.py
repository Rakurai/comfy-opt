"""The optimus `PlatformAdapter` for ComfyUI targets; the only module that imports optimus.

Optimus finds this class through the `clo.platforms` entry point and hands each hook the context
of one execution. The adapter is thin wiring over the plugin runner and evaluator, with one
execution path: `run` claims the output leaf optimus assigns (`claim_output_leaf`), or a fresh
run directory under the output root when standalone, and `evaluate` reports the run's native
metrics, constraints and evidence reference. It reads no ambient variable: the ComfyUI address,
the standalone run id and the analyst key arrive in the `env` optimus resolves for each recipient
from the manifest's declarations. The replica count and the analyst endpoint come from the
project's `clo/policy.yaml`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

import httpx
from clo.adapters.base import CheckContext, CheckObjection
from clo.adapters.base_adapter import (
    BasePlatformAdapter,
    EvaluatorFailure,
    PlatformFailure,
    claim_output_leaf,
)
from clo.models.evaluation import EvaluationResult, ExecutionConfig, RunnerOutput, ValidationError
from clo.models.manifest import Manifest

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.platform_schemas import PlatformConfig, PlatformPolicy, load_platform_policy
from comfy_opt.core.released_feedback import (
    describe_failure,
    redact_address,
    released_run_failure,
    safe_code,
)
from comfy_opt.core.result_mapping import map_evaluation, replica_count
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import AnalystSkipped, ExecutionIdentity, RunEvidence
from comfy_opt.core.scaffold_check import check_scaffold
from comfy_opt.evaluator import MediaCritic, evaluate_run
from comfy_opt.proposal_check import GUIDANCE, proposal_objections
from comfy_opt.runner import RunSource, run_evaluation
from comfy_opt.standalone_run import claim_standalone_run, output_root, select_analyst

_LOG = logging.getLogger(__name__)

URL_ENV = "COMFYUI_URL"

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

    def prompt_fragment(self) -> str:
        return GUIDANCE

    def check(self, diff: str, context: CheckContext) -> list[CheckObjection]:
        """Objections to a proposal that changes a frozen input, names a project image that does
        not exist or cannot be read. The working policy snapshot decides what is frozen."""
        messages = proposal_objections(context.worktree_path, context.policy.platform_policy)
        return [CheckObjection(severity="high", message=message) for message in messages]

    def scaffold_check(
        self, plugin_dir: Path, manifest: Manifest, env: Mapping[str, str]
    ) -> list[ValidationError]:
        url = _url(env)
        try:
            with self._connect(url) as source:
                source.check_reachable()
                installed = source.installed_models()
        except ComfyOptError as error:
            _LOG.warning("scaffold probe of ComfyUI failed (%s)", safe_code(error.code))
            address = redact_address(url)
            message = (
                f"ComfyUI is unreachable at {address}"
                if error.code == "comfy_unreachable"
                else f"ComfyUI at {address} gave an unusable answer ({safe_code(error.code)})"
            )
            return [ValidationError(message=message, category=error.code)]
        return [
            ValidationError(
                path=finding.target.file or "", message=finding.message, category=finding.rule
            )
            for finding in check_scaffold(plugin_dir, installed)
        ]

    def run(self, plugin_dir: Path, manifest: Manifest, config: ExecutionConfig) -> RunnerOutput:
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        url = _url(config.env)
        leaf = claim_output_leaf(config)
        try:
            if leaf is None:
                run_id = _declared(manifest.secrets.standalone_run_id, config.env)
                run_dir = claim_standalone_run(plugin_dir, platform, run_id)
            else:
                run_dir = RunDirectory.claim(leaf, _execution_identity(config))
            output = self._run(plugin_dir, platform, run_dir, url)
            failure = _evidence(output).failure
            if leaf is not None and failure is not None and failure.phase == "unreachable":
                # Inside an optimization the server lost mid-run is an environment fault, not a
                # verdict on the candidate: halt without a repair. Standalone keeps its outcome.
                raise ComfyUnreachableError(failure.message)
            return output
        except ComfyUnreachableError:
            raise PlatformFailure(f"ComfyUI is unreachable at {redact_address(url)}") from None
        except ComfyOptError as error:
            _LOG.warning("run failed (%s)", safe_code(error.code))
            raise PlatformFailure(released_run_failure(error.code, error.message)) from None

    def _run(
        self,
        plugin_dir: Path,
        platform: PlatformConfig,
        run_dir: RunDirectory,
        url: str,
    ) -> RunnerOutput:
        policy = load_platform_policy(plugin_dir)
        with self._connect(url) as source:
            evidence = run_evaluation(
                plugin_dir,
                source,
                run_dir,
                replicas=policy.seed_replicas,
                timeout_s=float(platform.run_timeout_s),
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
        self, output: RunnerOutput, plugin_dir: Path, manifest: Manifest, config: ExecutionConfig
    ) -> EvaluationResult:
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        evidence = _evidence(output)
        client: httpx.Client | None = None
        try:
            analyst: MediaCritic | AnalystSkipped
            analyst, client = select_analyst(
                platform, load_platform_policy(plugin_dir), config.env
            )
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
        run_manifest = result.manifest
        if run_manifest.state == "failed":
            # The images decoded but the analyst gave up on every one: scoring is unavailable.
            # The run keeps its images and statuses; the message holds no analyst output.
            raise EvaluatorFailure("the analyst could not judge any image of the run")
        mapping = map_evaluation(run_manifest, _evidence_ref(result.evidence_ref, config))
        details = {
            **result.details,
            "replica_count": replica_count(run_manifest).model_dump(),
        }
        if run_manifest.analyst_skipped is not None:
            return EvaluationResult(
                aggregate_metrics={},
                judgment="unjudged",
                constraints=dict(mapping.constraints),
                evidence_ref=mapping.evidence_ref,
                evaluator_version=mapping.evaluator_version,
                details=details,
            )
        return EvaluationResult(
            aggregate_metrics=dict(mapping.aggregate_metrics),
            constraints=dict(mapping.constraints),
            evidence_ref=mapping.evidence_ref,
            evaluator_version=mapping.evaluator_version,
            details=details,
        )

    def describe_runner_output(self, output: RunnerOutput) -> str:
        """The failed run as phase, code and failed node with a fixed sentence. The recorded
        message and the log capture stay in the run's local records and are never released."""
        return describe_failure(_evidence(output).failure)


def _declared(name: str | None, env: Mapping[str, str]) -> str | None:
    """The value of the variable the manifest declares under `name`, when one was supplied."""
    return env.get(name) if name else None


def _url(env: Mapping[str, str]) -> str:
    return env.get(URL_ENV) or DEFAULT_COMFYUI_URL


def _evidence_ref(reference: str, config: ExecutionConfig) -> str:
    """`reference` as the output root writes it, or relative to the project root when the run
    lives there instead (an optimization leaf), else as the evaluator wrote it."""
    if not Path(reference).is_absolute() or config.project_dir is None:
        return reference
    try:
        return Path(reference).resolve().relative_to(config.project_dir.resolve()).as_posix()
    except ValueError:
        return reference


def _execution_identity(config: ExecutionConfig) -> ExecutionIdentity:
    """The run, experiment and attempt optimus assigned this execution."""
    if config.run_id is None or config.experiment_id is None or config.attempt_id is None:
        raise PlatformFailure("the assigned output leaf lacks a run, experiment or attempt id")
    return ExecutionIdentity(
        run_id=config.run_id, experiment_id=config.experiment_id, attempt_id=config.attempt_id
    )


def _evidence(output: RunnerOutput) -> RunEvidence:
    return RunEvidence.from_artifacts(output.artifacts, output.stdout)
