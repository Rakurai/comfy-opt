"""The optimus `PlatformAdapter` for ComfyUI targets; the only module that imports optimus.

Optimus finds this class through the `clo.platforms` entry point and hands each hook the context
of one execution. The adapter is thin wiring over the plugin runner and evaluator, with one
execution path: `run` claims the output leaf optimus assigns (`claim_output_leaf`), or a fresh
run directory under the output root when standalone, and `evaluate` reports the run's native
metrics, constraints, evidence reference and the judge's feedback. `run` and `evaluate` read no
ambient variable: the ComfyUI address, the standalone run id and the analyst key arrive in the
`env` optimus resolves for each recipient from the manifest's declarations. `check` and
`prompt_fragment` run in optimus's own process with no declared environment, so they read only
`COMFYUI_URL`, which holds no secret. The replica count and the analyst endpoint come from the
policy file optimus passes as `config.policy_path`. `bootstrap` returns the starting manifest of a
project in memory.
"""

from __future__ import annotations

import logging
import os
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
from clo.models.manifest import DeclaredNames, Manifest, SecretsConfig, SurfaceEntry

from comfy_opt.catalog_check import CatalogSource, catalog_objections, model_lines
from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.platform_schemas import (
    ANALYST_KEY_ENV,
    PlatformConfig,
    PlatformPolicy,
    load_platform_policy,
)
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
from comfy_opt.core.workflow_file import WORKFLOW_FILE
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.evaluator import MediaCritic, evaluate_run
from comfy_opt.proposal_check import guidance, proposal_objections
from comfy_opt.runner import RunSource, run_evaluation
from comfy_opt.standalone_run import claim_standalone_run, output_root, select_analyst

_LOG = logging.getLogger(__name__)

URL_ENV = "COMFYUI_URL"

DEFAULT_COMFYUI_URL = "http://localhost:8188"


class ComfySource(RunSource, CatalogSource, Protocol):
    """What the scaffold check, the proposal check and the run ask of ComfyUI: the runner's calls,
    the node catalog and the models."""

    def installed_models(self) -> InstalledModels: ...


Connect = Callable[[str], AbstractContextManager[ComfySource]]


def connect_comfy(url: str) -> AbstractContextManager[ComfySource]:
    """Open the facade against `url`; closing the context closes the session."""
    return ComfyClient.connect(url)


def starting_manifest(name: str) -> Manifest:
    """The manifest of a new project: `workflow.json` is the one surface, `COMFYUI_URL` is an
    optional runner and scaffold variable, and the analyst's key an optional evaluator one."""
    return Manifest(
        id=name,
        name=name,
        platform="comfy-opt",
        surface=[
            SurfaceEntry(
                id="workflow",
                kind="workflow",
                path=WORKFLOW_FILE,
                description="the ComfyUI workflow in API format",
            )
        ],
        secrets=SecretsConfig(
            optional=[URL_ENV],
            scaffold=[URL_ENV],
            standalone_run_id="COMFY_OPT_RUN_ID",
            evaluator=DeclaredNames(optional=[ANALYST_KEY_ENV]),
        ),
    )


class ComfyOptPlatformAdapter(BasePlatformAdapter):
    platform_config_schema = PlatformConfig
    platform_policy_schema = PlatformPolicy

    def __init__(self, connect: Connect | None = None) -> None:
        super().__init__()
        self._connect: Connect = connect if connect is not None else connect_comfy

    def bootstrap(self, project_name: str) -> Manifest:
        return starting_manifest(project_name)

    def prompt_fragment(self) -> str:
        """The builder's guidance, then the model files ComfyUI has for the common loaders; the
        list is left out when ComfyUI cannot answer."""
        try:
            with self._connect(_ambient_url()) as source:
                lines = model_lines(source.installed_models())
        except ComfyOptError as error:
            _LOG.warning("model list left out of the guidance (%s)", safe_code(error.code))
            return guidance()
        return "\n\n".join([guidance(), *(["\n".join(lines)] if lines else [])])

    def check(self, diff: str, context: CheckContext) -> list[CheckObjection]:
        """Objections to a proposal that changes a frozen input, names a project image that does
        not exist or cannot be read, or names a class, input or model file ComfyUI lacks. The
        working policy snapshot decides what is frozen."""
        messages = proposal_objections(
            context.worktree_path, context.policy.platform_policy, self._catalog_objections
        )
        return [CheckObjection(severity="high", message=message) for message in messages]

    def _catalog_objections(self, graph: ApiWorkflow) -> list[str]:
        """ComfyUI's objections to `graph`; none, with a warning, when ComfyUI cannot answer."""
        try:
            with self._connect(_ambient_url()) as source:
                source.check_reachable()
                return catalog_objections(graph, source)
        except ComfyOptError as error:
            _LOG.warning("catalog objections skipped (%s)", safe_code(error.code))
            return []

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
            policy = load_platform_policy(config.policy_path)
            output = self._run(plugin_dir, platform, policy, run_dir, url)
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
        policy: PlatformPolicy,
        run_dir: RunDirectory,
        url: str,
    ) -> RunnerOutput:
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
                platform, load_platform_policy(config.policy_path), config.env
            )
            result = evaluate_run(
                plugin_dir,
                evidence,
                analyst,
                bimodality_threshold=platform.bimodality_threshold,
                output_root=output_root(plugin_dir, platform),
            )
        except ComfyOptError as error:
            # A malformed goal or policy: scoring is unavailable and the run keeps its images.
            _LOG.warning("evaluation failed (%s)", safe_code(error.code))
            message = f"the run could not be scored ({safe_code(error.code)})"
            raise EvaluatorFailure(message) from None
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
            feedback=result.feedback,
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


def _ambient_url() -> str:
    """The address for the hooks that optimus calls with no declared environment."""
    return _url(os.environ)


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
