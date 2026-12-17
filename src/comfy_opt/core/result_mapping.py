"""The optimus-independent mapping of a results manifest into the evaluation result's numbers.

The adapter wraps this in optimus's `EvaluationResult`; this module imports no optimus and reads
only the manifest's numeric part, never its `prose`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.run_record import ResultsManifest

type ConstraintStatus = Literal["passed", "failed", "unverified"]


class ResultMapping(BaseModel):
    """What a manifest contributes to an evaluation result.

    `aggregate_metrics` is the manifest's `aggregates` (no check counts); `constraints` is each
    check's aggregate status under its name, in manifest order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    aggregate_metrics: dict[str, float]
    constraints: dict[str, ConstraintStatus]
    evidence_ref: str
    evaluator_version: str


class ReplicaCount(BaseModel):
    """Seed replicas with at least one scored output, at least one decoded output, and in total."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scored: int
    decoded: int
    total: int


def map_evaluation(manifest: ResultsManifest, evidence_ref: str) -> ResultMapping:
    """The mapping of `manifest`, with `evidence_ref` as the reference to its evidence."""
    return ResultMapping(
        aggregate_metrics=dict(manifest.aggregates),
        constraints={name: check.status for name, check in manifest.checks.items()},
        evidence_ref=evidence_ref,
        evaluator_version=manifest.evaluator.version,
    )


def replica_count(manifest: ResultsManifest) -> ReplicaCount:
    """Count each replica once, however many output slots it has."""
    replicas = manifest.replicas
    return ReplicaCount(
        scored=sum(any(o.status == "scored" for o in r.outputs) for r in replicas),
        decoded=sum(any(o.decoded for o in r.outputs) for r in replicas),
        total=len(replicas),
    )
