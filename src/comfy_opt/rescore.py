"""`comfy-opt rescore`: score a finished run's retained images again under the current goal.

Everything is checked before a run is claimed or a request is made: the target, its goal, the
analyst endpoint and key, and the source run with each decoded output's bytes. The new run then
receives exactly the verified bytes at their retained paths and goes through `evaluate_run`, so
the evaluation and audit rules are the ones `clo evaluate` applies. Nothing here reaches ComfyUI,
and no optimus type is imported.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.rescore_source import VerifiedSource, read_source_run
from comfy_opt.core.result_mapping import (
    ConstraintStatus,
    ReplicaCount,
    map_evaluation,
    replica_count,
)
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_files import evidence_ref as evidence_reference
from comfy_opt.core.run_record import (
    Failure,
    ManifestFailure,
    OutputEvidence,
    ReplicaEvidence,
    RunEvidence,
    SourceRun,
)
from comfy_opt.evaluator import evaluate_run
from comfy_opt.standalone_run import (
    ANALYST_TIER,
    analyst_skip,
    claim_standalone_run,
    output_root,
    read_target_platform,
    select_analyst,
)

REPLICA_FAULT_MESSAGE = "The replica failed in the source run."


class RescoreResult(BaseModel):
    """What the command prints: the new run, where its images came from, and the result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    run_dir: str
    state: str
    failure: ManifestFailure | None
    source_run: SourceRun
    aggregate_metrics: dict[str, float]
    constraints: dict[str, ConstraintStatus]
    evidence_ref: str
    evaluator_version: str
    replica_count: ReplicaCount


def rescore_run(target: Path, source_dir: Path) -> RescoreResult:
    """Claim a new run under `target`'s output root, copy `source_dir`'s decoded outputs into it
    and score them with the current goal.

    Any refusal happens before the claim, and leaves the source and the output root as they were.
    A run whose analyst gives up is still claimed and written `failed`."""
    platform = read_target_platform(target)
    load_goal(target)
    skipped = analyst_skip(platform)
    if skipped is not None:
        raise _analyst_refusal(skipped.reason, skipped.variable)
    source = read_source_run(source_dir)
    root = output_root(target, platform)
    reference = _source_reference(source_dir, root, source)

    run = claim_standalone_run(target, platform)
    _copy_outputs(run, source)
    evidence = _evidence(run, source, reference)
    analyst, client = select_analyst(platform, run.path)
    try:
        evaluation = evaluate_run(
            target,
            evidence,
            analyst,
            bimodality_threshold=platform.bimodality_threshold,
            output_root=root,
        )
    finally:
        if client is not None:
            client.close()
    mapping = map_evaluation(evaluation.manifest, evaluation.evidence_ref)
    return RescoreResult(
        run_id=evidence.run_id,
        run_dir=evidence.run_dir,
        state=evaluation.manifest.state,
        failure=evaluation.manifest.failure,
        source_run=reference,
        aggregate_metrics=mapping.aggregate_metrics,
        constraints=mapping.constraints,
        evidence_ref=mapping.evidence_ref,
        evaluator_version=mapping.evaluator_version,
        replica_count=replica_count(evaluation.manifest),
    )


def _analyst_refusal(reason: str, variable: str | None) -> ComfyOptError:
    if reason == "analyst_not_configured":
        return ComfyOptError(
            "role_endpoints_missing",
            f"platform_config has no role_endpoints; rescoring needs the {ANALYST_TIER} endpoint",
        )
    return ComfyOptError(
        "endpoint_key_missing",
        f"the {ANALYST_TIER} endpoint's key variable {variable} is unset or empty",
        {"role": ANALYST_TIER, "variable": variable},
    )


def _source_reference(source_dir: Path, root: Path, source: VerifiedSource) -> SourceRun:
    """The immediate source: `evaluations/<id>` when it is in this output root, else its absolute
    path as named."""
    ref = evidence_reference(source_dir.resolve(), root.resolve())
    manifest = source.manifest
    return SourceRun(
        run_id=manifest.run_id,
        path=ref if not Path(ref).is_absolute() else str(source_dir.absolute()),
        graph_sha256=manifest.graph_sha256,
    )


def _copy_outputs(run: RunDirectory, source: VerifiedSource) -> None:
    """Write each verified output's bytes at its retained relative path; the paths were checked
    to have the shape `outputs/replica-<r>/<node>-<i>/<name>`, so none leaves the run."""
    for output in source.outputs:
        destination = run.path / output.file
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as handle:
            handle.write(output.data)


def _evidence(run: RunDirectory, source: VerifiedSource, reference: SourceRun) -> RunEvidence:
    """The evidence a render would have left: verified outputs keep their file, hash and the run
    that rendered them; every other slot stays expected and becomes missing."""
    manifest = source.manifest
    replicas: list[ReplicaEvidence] = []
    for replica in manifest.replicas:
        outputs: list[OutputEvidence] = []
        for result in replica.outputs:
            identity = result.identity
            verified = source.verified(replica.replica_index, result)
            if verified is None:
                outputs.append(
                    OutputEvidence(
                        node_id=identity.node_id,
                        output_index=identity.output_index,
                        missing=True,
                        rendered_run_id=identity.run_id,
                    )
                )
                continue
            outputs.append(
                OutputEvidence(
                    node_id=verified.node_id,
                    output_index=verified.output_index,
                    file=verified.file,
                    sha256=verified.sha256,
                    decoded=True,
                    width=verified.width,
                    height=verified.height,
                    rendered_run_id=identity.run_id,
                )
            )
        fault = replica.failure
        replicas.append(
            ReplicaEvidence(
                index=replica.replica_index,
                seeds=dict(replica.seeds),
                outputs=tuple(outputs),
                graph_sha256=replica.graph_sha256,
                failure=None
                if fault is None
                else Failure(phase=fault.phase, code=fault.code, message=REPLICA_FAULT_MESSAGE),
            )
        )
    return RunEvidence(
        run_id=run.run_id,
        run_dir=str(run.path),
        graph_sha256=manifest.graph_sha256,
        prompt_id=None,
        replicas=tuple(replicas),
        references=manifest.references,
        failure=None,
        logs=None,
        seed_strategy=manifest.seed_strategy,
        seed_detection=manifest.seed_detection,
        source_run=reference,
    )
