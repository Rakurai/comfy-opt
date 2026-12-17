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
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import ClassVar, Protocol

import httpx
from clo.adapters.base_adapter import BasePlatformAdapter
from clo.llm import StructuredOutputError, TransientCallError
from clo.messages import IterationContext
from clo.models.evaluation import EvaluationResult, ExecutionConfig, RunnerOutput, ValidationError
from clo.models.manifest import Manifest
from clo.role_runner import Endpoint, RoleRunner, SkillSpec, typed_call
from pydantic import BaseModel

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError
from comfy_opt.core.chain_start import check_chain_start
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.platform_schemas import PlatformConfig, PlatformPolicy, RoleEndpoint
from comfy_opt.core.result_mapping import map_evaluation, replica_count
from comfy_opt.core.run_files import RunDirectory, append_audit, mint_run_id, validate_run_id
from comfy_opt.core.run_record import AnalystSkipped, RunEvidence
from comfy_opt.core.scaffold_check import check_scaffold
from comfy_opt.core.seeds import STANDALONE_RUN_IDENTITY, chain_seed
from comfy_opt.evaluator import MediaCritic, evaluate_run
from comfy_opt.runner import ReplicaSettings, RunSource, run_evaluation
from comfy_opt.vision_analyst import ChatVisionAnalyst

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


ROLE_TIERS = {
    "experiment_planner": "frontier",
    "patch_proposer": "frontier",
    "success_evaluator": "local",
    "failure_evaluator": "local",
    "visual_analyst": "local",
}


def open_analyst_http(timeout_s: float) -> httpx.Client:
    """The HTTP client the visual analyst calls its endpoint with; each request waits at most
    `timeout_s` seconds."""
    return httpx.Client(timeout=timeout_s)


class ComfyRoleRunner:
    """Optimus's call machinery, addressed at the endpoint of the role's tier.

    Retry, transient classification and the halt mapping stay in optimus's `typed_call`. Each
    call appends role, endpoint, tier and outcome to the iteration's trust audit; nothing from
    a prompt or an output, and no key. The outcome is `ok`, `transient`, `schema`, or `other` for
    any other exit, including a cancellation; the line is written before the exception propagates.
    """

    supported_harness_aliases: ClassVar[set[str]] = set()

    def __init__(self, role: str, tier: str) -> None:
        self._role = role
        self._tier = tier

    async def run_role[T: BaseModel](
        self,
        instructions: str,
        dynamic_prompt: str,
        skills: Sequence[SkillSpec],
        response_format: type[T],
        ctx: IterationContext,
    ) -> T:
        config = PlatformConfig.model_validate(ctx.manifest.platform_config or {})
        if config.role_endpoints is None:
            raise ComfyOptError("internal_error", "the manifest has no role_endpoints block")
        tier: RoleEndpoint = getattr(config.role_endpoints, self._tier)
        key = os.environ.get(tier.api_key_env)
        if key is None:
            raise ComfyOptError(
                "internal_error", f"environment variable {tier.api_key_env} is not set"
            )
        stop = ctx.policy.stop_conditions
        outcome = "other"
        try:
            result = await typed_call(
                instructions=instructions,
                prompt=dynamic_prompt,
                response_format=response_format,
                deployment=tier.model,
                schema_retry_cap=stop.schema_retry_cap,
                transient_retry_cap=stop.transient_retry_cap,
                skills=skills,
                agent_name=self._role.replace("_", "-"),
                endpoint=Endpoint(base_url=tier.base_url, api_key=key),
            )
            outcome = "ok"
            return result
        except TransientCallError:
            outcome = "transient"
            raise
        except StructuredOutputError:
            outcome = "schema"
            raise
        finally:
            self._audit(ctx, tier.base_url, outcome)

    def _audit(self, ctx: IterationContext, base_url: str, outcome: str) -> None:
        if ctx.output_dir is None:
            return
        append_audit(
            ctx.output_dir, role=self._role, endpoint=base_url, tier=self._tier, outcome=outcome
        )


class ComfyOptPlatformAdapter(BasePlatformAdapter):
    platform_config_schema = PlatformConfig
    platform_policy_schema = PlatformPolicy

    def __init__(self, connect: Connect | None = None) -> None:
        super().__init__()
        self._connect: Connect = connect if connect is not None else connect_comfy
        self._chain_started = False

    def role_runner(self, role: str) -> RoleRunner:
        tier = ROLE_TIERS.get(role)
        if tier is None:
            raise ComfyOptError("internal_error", f"role {role!r} has no endpoint tier")
        return ComfyRoleRunner(role, tier)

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
            run_id = validate_run_id(os.environ.get(RUN_ID_ENV) or mint_run_id())
            root = plugin_dir / (platform.output_root or DEFAULT_OUTPUT_ROOT)
            run_dir = RunDirectory.create(root, run_id)
            return self._run(
                plugin_dir, platform, run_dir, STANDALONE_RUN_IDENTITY,
                trusted_dir=None, raise_unreachable=True,
            )  # fmt: skip
        chain_start = not self._chain_started
        self._chain_started = True
        if chain_start:
            check_chain_start(plugin_dir, platform, config.output_dir, os.environ)
        run_dir = RunDirectory.claim(config.output_dir)
        return self._run(
            plugin_dir, platform, run_dir, config.output_dir.name,
            trusted_dir=_checkout_of(plugin_dir), raise_unreachable=chain_start,
        )  # fmt: skip

    def _run(
        self,
        plugin_dir: Path,
        platform: PlatformConfig,
        run_dir: RunDirectory,
        run_identity: str,
        *,
        trusted_dir: Path | None,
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
                    trusted_dir=trusted_dir,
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
            analyst, client = self._analyst(platform, Path(evidence.run_dir))
            result = evaluate_run(
                plugin_dir,
                evidence,
                analyst,
                trusted_dir=_checkout_of(plugin_dir),
                bimodality_threshold=platform.bimodality_threshold,
                output_root=plugin_dir / (platform.output_root or DEFAULT_OUTPUT_ROOT),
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
        return EvaluationResult(
            aggregate_metrics=metrics,
            evaluator_version=mapping.evaluator_version,
            details={
                **result.details,
                "constraints": dict(mapping.constraints),
                "evidence_ref": mapping.evidence_ref,
                "evaluator_version": mapping.evaluator_version,
                "replica_count": replica_count(result.manifest).model_dump(),
            },
        )

    def _analyst(
        self, platform: PlatformConfig, run_dir: Path
    ) -> tuple[MediaCritic | AnalystSkipped, httpx.Client | None]:
        """The analyst the configuration selects, with the HTTP client it owns, or the record of
        why none runs: no `role_endpoints`, or an unset or empty key variable on the tier."""
        if platform.role_endpoints is None:
            return AnalystSkipped(reason="analyst_not_configured"), None
        tier = ROLE_TIERS["visual_analyst"]
        endpoint: RoleEndpoint = getattr(platform.role_endpoints, tier)
        key = os.environ.get(endpoint.api_key_env)
        if not key:
            return AnalystSkipped(reason="analyst_key_missing", variable=endpoint.api_key_env), None
        client = open_analyst_http(float(platform.analyst_timeout_s))
        analyst = ChatVisionAnalyst(endpoint, key, tier=tier, client=client, audit_dir=run_dir)
        return analyst, client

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


def _checkout_of(plugin_dir: Path) -> Path | None:
    """The chain's own checkout when `plugin_dir` is a linked worktree, else None.

    The checkout is the parent of the worktree's common git directory; the gitignored sidecar
    lives there, and a worktree holds only tracked files.
    """
    if not (plugin_dir / ".git").is_file():
        return None
    try:
        command = ["git", "-C", str(plugin_dir), "rev-parse"]
        command += ["--path-format=absolute", "--git-common-dir"]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as error:
        raise ComfyOptError("git_failed", f"git rev-parse failed: {error}") from error
    if done.returncode != 0:
        raise ComfyOptError("git_failed", f"git rev-parse failed: {done.stderr.strip()}")
    return Path(done.stdout.strip()).parent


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
