"""The plugin evaluator (ADR-0017): score a run's evidence and write its manifest.

The stub scorer stands in for the vision analyst and objective metrics, which belong to the
evaluator feature. Never imports optimus; the adapter wraps `Evaluation` as `EvaluationResult`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Protocol

from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import (
    EVALUATOR_FAILED,
    EvaluatorInfo,
    Failure,
    ManifestFailure,
    OutputEvidence,
    OutputIdentity,
    OutputResult,
    OutputStatus,
    ReplicaResult,
    ResultsManifest,
    RunEvidence,
)

STUB_EVALUATOR_VERSION = "stub-1"
STUB_SCORE = 0.0


class ScoringError(Exception):
    """A scorer could not score the image it was given."""


class Scorer(Protocol):
    def score(self, image: Path, axes: Sequence[str]) -> Mapping[str, float]:
        """One score in [0, 1] for each of `axes`, or raise `ScoringError`."""
        ...


class StubScorer:
    """Scores every axis `STUB_SCORE`: structurally valid, and no assessment of the image."""

    def score(self, image: Path, axes: Sequence[str]) -> Mapping[str, float]:
        return dict.fromkeys(axes, STUB_SCORE)


@dataclass(frozen=True)
class Evaluation:
    aggregate_metrics: dict[str, float]
    details: dict[str, Any]
    manifest: ResultsManifest


def evaluate_run(
    target: Path,
    evidence: RunEvidence,
    scorer: Scorer | None = None,
    *,
    trusted_dir: Path | None = None,
) -> Evaluation:
    """Write the run's manifest, then its final status, and return the optimus-facing result.

    Comparable evidence is scored per decoded output with `scorer` (default `StubScorer`);
    aggregates are the per-axis median across scored outputs plus `weighted_blend` under the
    goal's normalized axis weights. Evidence that is not comparable yields no scores and empty
    aggregates, and its manifest and status read `failed`. The sidecar is read from
    `trusted_dir` when given.
    """
    axes = load_goal(target, trusted_dir).goal.axes
    names = [axis.name for axis in axes]
    run = RunDirectory.open(Path(evidence.run_dir))
    comparable = evidence.comparable
    used = scorer or StubScorer()

    replicas: list[ReplicaResult] = []
    errors: dict[str, str] = {}
    for replica in evidence.replicas:
        outputs: list[OutputResult] = []
        for raw in replica.outputs:
            outputs.append(
                _result(run, evidence.run_id, replica.index, raw, names, used, comparable)
            )
            if raw.error is not None:
                errors[_slot(replica.index, raw.node_id, raw.output_index)] = raw.error
        replicas.append(
            ReplicaResult(replica_index=replica.index, seeds=replica.seeds, outputs=tuple(outputs))
        )

    rows = [
        o.scores
        for r in replicas
        for o in r.outputs
        if o.status == "scored" and o.scores is not None
    ]
    failure = evidence.failure
    if not rows and failure is None:
        failure = Failure(code=EVALUATOR_FAILED, message="No output could be scored.")
    aggregates = _aggregate(rows, {a.name: a.weight for a in axes}) if rows else {}

    prose: dict[str, Any] = {"outputs": errors}
    if failure is not None:
        prose["failure"] = failure.message
    manifest = ResultsManifest(
        run_id=evidence.run_id,
        state="complete" if failure is None else "failed",
        graph_sha256=evidence.graph_sha256,
        evaluator=EvaluatorInfo(version=STUB_EVALUATOR_VERSION, kind="stub"),
        replicas=tuple(replicas),
        aggregates=aggregates,
        references=evidence.references,
        failure=None
        if failure is None
        else ManifestFailure(phase=failure.phase, code=failure.code),
        prose=prose,
    )
    run.write_manifest(manifest)
    run.write_status(manifest.state, failure)

    details: dict[str, Any] = {
        "run_id": evidence.run_id,
        "run_dir": evidence.run_dir,
        "evaluator": {"version": STUB_EVALUATOR_VERSION, "kind": "stub"},
        "outputs": {
            _slot(r.replica_index, o.identity.node_id, o.identity.output_index): o.status
            for r in replicas
            for o in r.outputs
        },
    }
    if failure is not None:
        details["failure"] = failure.model_dump()
    return Evaluation(aggregate_metrics=aggregates, details=details, manifest=manifest)


def _slot(replica_index: int, node_id: str, output_index: int) -> str:
    return f"replica-{replica_index}/{node_id}-{output_index}"


def _result(
    run: RunDirectory,
    run_id: str,
    replica_index: int,
    raw: OutputEvidence,
    axes: Sequence[str],
    scorer: Scorer,
    comparable: bool,
) -> OutputResult:
    status: OutputStatus
    scores: dict[str, float] | None = None
    if raw.missing or raw.file is None:
        status = "missing"
    elif not raw.decoded:
        status = "render_failed"
    elif not comparable:
        # A recorded fault means nothing is compared, though the decoded image is retained.
        status = "evaluator_failed_with_image"
    elif not (run.path / raw.file).is_file():
        status = "evaluator_failed_without_image"
    else:
        try:
            scores = _score(scorer, run.path / raw.file, axes)
            status = "scored"
        except ScoringError:
            status = "evaluator_failed_with_image"
    return OutputResult(
        identity=OutputIdentity(
            run_id=run_id,
            replica_index=replica_index,
            node_id=raw.node_id,
            output_index=raw.output_index,
        ),
        status=status,
        file=None if status == "missing" else raw.file,
        sha256=raw.sha256,
        decoded=raw.decoded,
        width=raw.width,
        height=raw.height,
        scores=scores,
    )


def _score(scorer: Scorer, image: Path, axes: Sequence[str]) -> dict[str, float]:
    row = scorer.score(image, axes)
    if set(row) != set(axes):
        raise ScoringError("The scorer did not return exactly the requested axes.")
    return {name: row[name] for name in axes}


def _aggregate(
    rows: Sequence[Mapping[str, float]], weights: Mapping[str, float]
) -> dict[str, float]:
    medians = {name: float(median(row[name] for row in rows)) for name in weights}
    total = sum(weights.values())
    blend = sum(weights[name] / total * medians[name] for name in weights)
    return {**medians, "weighted_blend": blend}
