"""The optimus `PlatformAdapter` for ComfyUI targets; the only module that imports optimus.

Optimus finds this class through the `clo.platforms` entry point and hands each hook the context
of one execution. The adapter is thin wiring over the plugin runner and evaluator, with one
execution path for a directed change, a search and standalone evaluation: `apply_request` and
`prepare` judge a candidate, `run` claims the output leaf optimus assigns (`claim_output_leaf`),
or a fresh run directory under the output root when standalone, submits what was approved and
reports its receipts, and `evaluate` reports the run's native metrics, constraints and evidence
reference. It reads no ambient variable: the ComfyUI address,
the standalone run id and the analyst key arrive in the `env` optimus resolves for each recipient
from the manifest's declarations.
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable, Iterable, Mapping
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
from clo.models.domain import (
    Blocker,
    DomainContext,
    DomainPreparation,
    ExecutionFacts,
    OutputSlot,
    PreparationContext,
    RealizedSeed,
    Submission,
    Work,
)
from clo.models.evaluation import EvaluationResult, ExecutionConfig, RunnerOutput, ValidationError
from clo.models.manifest import Manifest

from comfy_opt.comfy_client import ComfyClient, ComfyUnreachableError
from comfy_opt.core.assembler import expected_outputs
from comfy_opt.core.child_env import git_environment
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.platform_schemas import PlatformConfig, PlatformPolicy
from comfy_opt.core.released_feedback import (
    describe_failure,
    redact_address,
    released_run_failure,
    safe_code,
)
from comfy_opt.core.result_mapping import map_evaluation, replica_count
from comfy_opt.core.run_files import STATUS_FILE, RunDirectory
from comfy_opt.core.run_record import AnalystSkipped, ExecutionIdentity, RunEvidence, RunState
from comfy_opt.core.scaffold_check import check_scaffold
from comfy_opt.core.seeds import STANDALONE_RUN_IDENTITY, chain_seed
from comfy_opt.domain_prepare import Plan, Problem, plan_candidate, write_request
from comfy_opt.domain_run import Approved, Report, refusal, report, seed_refusal
from comfy_opt.evaluator import MediaCritic, evaluate_run
from comfy_opt.proposal_check import GUIDANCE, proposal_objections
from comfy_opt.runner import (
    REFUSED,
    RecoveryRefused,
    ReplicaSettings,
    RunSource,
    recover_staged,
    run_staged,
)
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
        """Objections to a proposal that changes a frozen input or one a bound upload supplies,
        or that no longer assembles. The working policy snapshot decides what is frozen."""
        messages = proposal_objections(context.worktree_path, context.policy.platform_policy)
        return [CheckObjection(severity="high", message=message) for message in messages]

    def scaffold_check(
        self, plugin_dir: Path, manifest: Manifest, env: Mapping[str, str]
    ) -> list[ValidationError]:
        config = PlatformConfig.model_validate(manifest.platform_config or {})
        undeclared = _undeclared_analyst_key(config, manifest)
        url = _url(config, env)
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
            return [*undeclared, ValidationError(message=message, category=error.code)]
        return [
            *undeclared,
            *(
                ValidationError(
                    path=finding.target.file or "", message=finding.message, category=finding.rule
                )
                for finding in check_scaffold(plugin_dir, installed)
            ),
        ]

    def run(self, plugin_dir: Path, manifest: Manifest, config: ExecutionConfig) -> RunnerOutput:
        if config.domain is None:
            # The engine's own execution always supplies what was approved; without it nothing
            # authorizes this run, so there is no claim, upload or submission to make.
            raise PlatformFailure("the execution carries no approval from the engine")
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        url = _url(platform, config.env)
        leaf = claim_output_leaf(config)
        try:
            if leaf is None:
                run_id = _declared(manifest.secrets.standalone_run_id, config.env)
                run_dir = claim_standalone_run(plugin_dir, platform, run_id)
                identity = STANDALONE_RUN_IDENTITY
            else:
                execution = _execution_identity(config)
                run_dir = RunDirectory.claim(leaf, execution)
                identity = f"{execution.run_id}/{execution.experiment_id}"
            return self._run(
                plugin_dir, platform, run_dir, identity, url, config, config.domain, leaf is None
            )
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
        run_identity: str,
        url: str,
        config: ExecutionConfig,
        context: DomainContext,
        standalone: bool,
    ) -> RunnerOutput:
        """Judge the checkout once, check it against what was approved, submit the staged
        execution once per replica and report each receipt. Nothing is read from the files, the
        images or the catalog again after the judgement."""
        approved = _approved(context)
        project = config.project_dir or plugin_dir
        settings = ReplicaSettings(
            count=platform.seed_replicas,
            chain_seed=_chain_seed(plugin_dir, platform.chain_seed),
            run_identity=run_identity,
        )
        with self._connect(url) as source:
            plan = plan_candidate(
                plugin_dir,
                source,
                project=project,
                base=context.base_commit,
                platform_policy=None,
                configured_replicas=platform.seed_replicas,
            )
            reason = refusal(plan, approved)
            executed = run_staged(
                plan.staged,
                source,
                run_dir,
                settings,
                timeout_s=float(platform.run_timeout_s),
                authorize=lambda seeds: reason or seed_refusal(seeds, approved),
            )
        evidence = executed.evidence
        failure = evidence.failure
        if not executed.receipts and failure is not None and failure.phase == "unreachable":
            raise ComfyUnreachableError(failure.message)  # nothing was submitted: halt, no verdict
        root = run_dir.path if standalone else project
        account = report(
            evidence,
            executed.receipts,
            replicas=plan.replicas,
            expected=tuple(expected_outputs(plan.staged.graph)),
            settings=plan.settings,
            seed=plan.seed,
            run_dir=run_dir.path,
            root=root,
        )
        if account.outcome in ("succeeded", "partial") and failure is None and not standalone:
            # Settled before the engine digests the directory: a later measurement must not
            # rewrite a file the execution already advertised as its evidence. A standalone run
            # has no digest; its evaluation publishes the manifest and then settles the status.
            run_dir.write_status("complete")
        if failure is not None and failure.code == REFUSED:
            _LOG.warning("run refused before submission")
        return RunnerOutput(
            exit_code=0 if evidence.failure is None else 1,
            stdout=evidence.logs,
            stderr=None,
            artifacts=evidence.to_artifacts(),
            execution=_facts(account, run_dir.path.resolve() if standalone else None),
        )

    def recover(self, manifest: Manifest, config: ExecutionConfig) -> RunnerOutput:
        """Resume the attempt `config` names from its own journal and ask the server only about
        the jobs it acknowledged. Nothing is rendered, uploaded or submitted, and no approval is
        made again: the execution, its leaf and what was approved are the original's. An attempt
        whose journal, retained bytes or job cannot be established is refused and left as it was;
        a lookup that cannot finish reports what it retained and stays uncertain."""
        context, leaf, project = config.domain, config.output_dir, config.project_dir
        if context is None or leaf is None or project is None:
            raise PlatformFailure("the recovery carries no approval, output location or project")
        platform = PlatformConfig.model_validate(manifest.platform_config or {})
        url = _url(platform, config.env)
        run_dir = RunDirectory.open(leaf, _execution_identity(config))
        try:
            executed = recover_staged(
                lambda: self._connect(url), run_dir, timeout_s=float(platform.run_timeout_s)
            )
        except RecoveryRefused as refused:
            code = f" ({safe_code(refused.code)})" if refused.code else ""
            raise PlatformFailure(f"{refused}{code}") from None
        evidence = executed.evidence
        account = report(
            evidence,
            executed.receipts,
            replicas=executed.replicas,
            expected=executed.expected,
            settings=context.settings,
            seed=context.seed,
            run_dir=leaf,
            root=project,
        )
        _settle_status(run_dir, account, evidence)
        return RunnerOutput(
            exit_code=0 if evidence.failure is None else 1,
            stdout=evidence.logs,
            stderr=None,
            artifacts=evidence.to_artifacts(),
            execution=_facts(account, None),
        )

    def apply_request(self, request: dict[str, object], candidate_dir: Path) -> list[Blocker]:
        """Write a literal change into `candidate_dir`'s files, or name what prevents it."""
        try:
            problems = write_request(request, candidate_dir)
        except ComfyOptError as error:
            _LOG.warning("applying a request failed (%s)", safe_code(error.code))
            raise PlatformFailure(
                f"the request could not be applied ({safe_code(error.code)})"
            ) from None
        return _blockers(problems)

    def prepare(self, candidate_dir: Path, context: PreparationContext) -> DomainPreparation:
        """What executing `candidate_dir` would do, for any caller, with nothing run. The node
        catalog is read once, from the `COMFYUI_URL` the manifest declares for the scaffold
        probe; no other declared value reaches it."""
        platform = PlatformConfig.model_validate(context.manifest.platform_config or {})
        url = _url(platform, context.env)
        try:
            with self._connect(url) as source:
                plan = plan_candidate(
                    candidate_dir,
                    source,
                    project=context.project_dir,
                    base=context.base_commit,
                    platform_policy=context.platform_policy,
                    configured_replicas=platform.seed_replicas,
                )
        except ComfyUnreachableError:
            raise PlatformFailure(f"ComfyUI is unreachable at {redact_address(url)}") from None
        except ComfyOptError as error:
            _LOG.warning("preparation failed (%s)", safe_code(error.code))
            raise PlatformFailure(f"preparation failed ({safe_code(error.code)})") from None
        return _preparation(plan)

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
            analyst, client = select_analyst(platform, config.env)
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


def _settle_status(run_dir: RunDirectory, account: Report, evidence: RunEvidence) -> None:
    """The status a recovered attempt ends with, written before the engine digests the
    directory and only when it differs: a settled status is never rewritten. An attempt that is
    still uncertain keeps the status it had."""
    if account.outcome in ("succeeded", "partial") and evidence.failure is None:
        state: RunState = "complete"
    elif account.outcome == "failed" and evidence.failure is not None:
        state = "failed"
    else:
        return
    if run_dir.read_status().state != state:
        run_dir.write_status(state, evidence.failure)


def _preparation(plan: Plan) -> DomainPreparation:
    return DomainPreparation(
        blockers=_blockers(plan.problems),
        inputs=plan.inputs,
        targets=list(plan.targets),
        settings=plan.settings,
        seed=plan.seed,
        expected_work=Work(
            submissions=plan.submissions, replicas=plan.replicas, outputs=plan.outputs
        ),
        facts=plan.facts,
    )


def _approved(context: DomainContext) -> Approved:
    """What the caller approved, as the values the platform compares its own execution with."""
    return Approved(
        facts=context.facts,
        inputs={item.slot: item.sha256 for item in context.inputs},
        settings=context.settings,
        seed=context.seed,
        submissions=context.limits.submissions,
        replicas=context.limits.replicas,
        outputs=context.limits.outputs,
    )


def _facts(account: Report, standalone_root: Path | None) -> ExecutionFacts:
    return ExecutionFacts(
        outcome=account.outcome,
        settings=account.settings,
        seed=account.seed,
        submissions=[
            Submission(replica=replica, reference=reference, state=state)
            for replica, reference, state in account.receipts
        ],
        seeds=[RealizedSeed(replica=s.replica, location=s.location, value=s.value)
               for s in account.seeds],
        outputs=[
            OutputSlot(slot=o.slot, replica=o.replica, file=o.file, failure=o.failure)
            for o in account.outputs
        ],
        files=[f for f in account.files if standalone_root is None or f != STATUS_FILE],
        standalone_root=standalone_root,
    )  # fmt: skip


def _blockers(problems: Iterable[Problem]) -> list[Blocker]:
    return [Blocker(code=problem.code, message=problem.message) for problem in problems]


def _undeclared_analyst_key(config: PlatformConfig, manifest: Manifest) -> list[ValidationError]:
    """The finding for an analyst whose key variable the evaluator is not declared to receive: the
    key would never reach it, so every evaluation would skip the analyst. Reads names only."""
    if config.analyst is None:
        return []
    name = config.analyst.api_key_env
    evaluator = manifest.secrets.evaluator
    if name in (*evaluator.required, *evaluator.optional):
        return []
    message = (
        f"the analyst's key variable {name} is not declared for the evaluator; "
        "add it to secrets.evaluator.optional"
    )
    return [ValidationError(path="clo/manifest.json", message=message, category="analyst_key")]


def _declared(name: str | None, env: Mapping[str, str]) -> str | None:
    """The value of the variable the manifest declares under `name`, when one was supplied."""
    return env.get(name) if name else None


def _url(config: PlatformConfig, env: Mapping[str, str]) -> str:
    return config.comfyui_url or env.get(URL_ENV) or DEFAULT_COMFYUI_URL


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


def _chain_seed(plugin_dir: Path, override: int | None) -> int:
    """The chain seed: the configured override, otherwise derived from the target's first commit."""
    if override is not None:
        return chain_seed("", override)
    command = ["git", "-C", str(plugin_dir), "rev-list", "--max-parents=0", "HEAD"]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, check=False, env=git_environment()
        )
    except OSError as error:
        raise ComfyOptError("git_failed", f"git rev-list failed: {error}") from error
    if done.returncode != 0:
        _LOG.warning("git rev-list failed with status %d", done.returncode)
        raise ComfyOptError("git_failed", f"git rev-list failed with status {done.returncode}")
    roots = done.stdout.split()
    if not roots:
        raise ComfyOptError("git_failed", "git rev-list found no first commit")
    return chain_seed(roots[-1])


def _evidence(output: RunnerOutput) -> RunEvidence:
    return RunEvidence.from_artifacts(output.artifacts, output.stdout)
