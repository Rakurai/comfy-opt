"""The plugin evaluator (ADR-0017): score a run's evidence and write its manifest.

The stub scorer stands in for the vision analyst, which belongs to the evaluator feature.
Objective metrics are measured here for every decoded output. Never imports optimus; the
adapter wraps `Evaluation` as `EvaluationResult`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median, pstdev
from typing import Any, Protocol

from PIL import Image

from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.objective_metrics import METRICS_VERSION, measure
from comfy_opt.core.platform_schemas import DEFAULT_BIMODALITY_THRESHOLD
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import (
    EVALUATOR_FAILED,
    MISSING_EVIDENCE_KINDS,
    EvaluatorComponents,
    EvaluatorInfo,
    EvaluatorKind,
    Failure,
    ManifestFailure,
    MissingEvidence,
    MissingEvidenceKind,
    ObjectiveMetrics,
    OutputEvidence,
    OutputIdentity,
    OutputResult,
    OutputStatus,
    ReplicaEvidence,
    ReplicaResult,
    ResultsManifest,
    RunEvidence,
)

EVALUATOR_VERSION = "pipeline-1"
STUB_SCORE = 0.0


class ScoringError(Exception):
    """A scorer could not score the image it was given."""


@dataclass(frozen=True)
class AnalystIdentity:
    """What a scorer records of itself: identifiers only, never a URL, key or free text."""

    kind: EvaluatorKind
    analyst: str
    analyst_model: str | None = None
    analyst_prompt_version: str | None = None


class Scorer(Protocol):
    @property
    def identity(self) -> AnalystIdentity:
        """The analyst this scorer stands for, recorded in the manifest's evaluator."""
        ...

    def score(self, image: Path, axes: Sequence[str]) -> Mapping[str, float]:
        """One score in [0, 1] for each of `axes`, or raise `ScoringError`."""
        ...


class StubScorer:
    """Scores every axis `STUB_SCORE`: structurally valid, and no assessment of the image."""

    identity = AnalystIdentity(kind="stub", analyst="stub")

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
    bimodality_threshold: float = DEFAULT_BIMODALITY_THRESHOLD,
) -> Evaluation:
    """Write the run's manifest, then its final status, and return the optimus-facing result.

    Every output whose retained file decodes is also measured (`objective_metrics`), whatever
    the run's state, and the manifest's `metrics` is the per-measure median over those outputs,
    each counted. Outputs with no decoded slot carry `replica_failed` missing evidence.
    Comparable evidence is scored per decoded output with `scorer` (default `StubScorer`);
    outputs with identical image bytes form a dedupe group, scored once and counted once per
    member. Aggregates are the per-axis median across scored outputs, `weighted_blend` as the
    median of the output blends under the goal's normalized axis weights, and
    `weighted_blend_std`. Evidence that is not comparable yields no scores and empty
    aggregates, and its manifest and status read `failed`. The sidecar is read from
    `trusted_dir` when given; `bimodality_threshold` is the instability cutoff.
    """
    axes = load_goal(target, trusted_dir).goal.axes
    names = [axis.name for axis in axes]
    run = RunDirectory.open(Path(evidence.run_dir))
    comparable = evidence.comparable
    used = scorer or StubScorer()
    evaluator = EvaluatorInfo(
        version=EVALUATOR_VERSION,
        kind=used.identity.kind,
        components=EvaluatorComponents(
            analyst=used.identity.analyst,
            analyst_model=used.identity.analyst_model,
            analyst_prompt_version=used.identity.analyst_prompt_version,
            metrics=METRICS_VERSION,
        ),
    )

    replicas: list[ReplicaResult] = []
    errors: dict[str, str] = {}
    replica_faults: dict[str, str] = {}
    groups = _Groups()
    for replica in evidence.replicas:
        outputs: list[OutputResult] = []
        for raw in replica.outputs:
            outputs.append(
                _result(run, evidence.run_id, replica.index, raw, names, used, comparable, groups)
            )
            if raw.error is not None:
                errors[_slot(replica.index, raw.node_id, raw.output_index)] = raw.error
        replicas.append(_replica_result(replica, outputs, replica_faults))

    rows = [
        o.scores
        for r in replicas
        for o in r.outputs
        if o.status == "scored" and o.scores is not None
    ]
    total = sum(len(r.outputs) for r in replicas)
    failure = evidence.failure
    if not rows and failure is None:
        failure = Failure(code=EVALUATOR_FAILED, message="No output could be scored.")
    weights = {a.name: a.weight for a in axes}
    aggregates = _aggregate(rows, weights) if rows else {}

    prose: dict[str, Any] = {"outputs": errors}
    if replica_faults:
        prose["replicas"] = replica_faults
    if failure is not None:
        prose["failure"] = failure.message
    manifest = ResultsManifest(
        run_id=evidence.run_id,
        state="complete" if failure is None else "failed",
        graph_sha256=evidence.graph_sha256,
        evaluator=evaluator,
        replicas=tuple(replicas),
        aggregates=aggregates,
        references=evidence.references,
        failure=None
        if failure is None
        else ManifestFailure(phase=failure.phase, code=failure.code),
        prose=prose,
        seed_strategy=evidence.seed_strategy,
        seed_detection=evidence.seed_detection,
        metrics=_median_metrics(
            [o.metrics for r in replicas for o in r.outputs if o.metrics is not None]
        ),
        missing_evidence=_count_missing(replicas),
    )
    run.write_manifest(manifest)
    run.write_status(manifest.state, failure)

    details: dict[str, Any] = {
        "run_id": evidence.run_id,
        "run_dir": evidence.run_dir,
        "evaluator": evaluator.model_dump(),
        "outputs": {
            _slot(r.replica_index, o.identity.node_id, o.identity.output_index): o.status
            for r in replicas
            for o in r.outputs
        },
    }
    if evidence.seed_strategy is not None:
        details["seed_strategy"] = evidence.seed_strategy.model_dump()
    if len(rows) >= 2:
        details["instability"] = _instability(rows, weights, total, bimodality_threshold)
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
    groups: _Groups,
) -> OutputResult:
    status: OutputStatus
    scores: dict[str, float] | None = None
    metrics: ObjectiveMetrics | None = None
    group: int | None = None
    if raw.missing or raw.file is None:
        status = "missing"
    elif not raw.decoded:
        status = "render_failed"
    else:
        group = groups.number(raw.sha256)
        judged = groups.judgments.get(group) if group is not None else None
        if judged is not None:
            status, scores = judged
        else:
            status, scores = _judge(run, raw.file, axes, scorer, comparable)
            if group is not None:
                groups.judgments[group] = (status, scores)
        metrics = _metrics(run, raw.file, group, groups)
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
        scores=None if scores is None else dict(scores),
        dedupe_group=group,
        metrics=metrics,
        missing_evidence=(
            (MissingEvidence(kind="replica_failed"),)
            if status in ("missing", "render_failed")
            else ()
        ),
    )


class _Groups:
    """Dedupe groups in order of first appearance, with the verdict on each group's first member."""

    def __init__(self) -> None:
        self._numbers: dict[str, int] = {}
        self.judgments: dict[int, tuple[OutputStatus, dict[str, float] | None]] = {}
        self.measures: dict[int, ObjectiveMetrics | None] = {}

    def number(self, sha256: str | None) -> int | None:
        if sha256 is None:
            return None
        return self._numbers.setdefault(sha256, len(self._numbers))


def _metrics(
    run: RunDirectory, file: str, group: int | None, groups: _Groups
) -> ObjectiveMetrics | None:
    """The metrics of the retained file, once per dedupe group; `None` when it cannot be read."""
    if group is not None and group in groups.measures:
        return groups.measures[group]
    measured = _measure_file(run.path / file)
    if group is not None:
        groups.measures[group] = measured
    return measured


def _measure_file(path: Path) -> ObjectiveMetrics | None:
    try:
        with Image.open(path) as image:
            image.load()
            loaded = image.copy()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return measure(loaded)


def _median_metrics(rows: Sequence[ObjectiveMetrics]) -> ObjectiveMetrics | None:
    if not rows:
        return None
    return ObjectiveMetrics(
        **{
            name: float(median(getattr(row, name) for row in rows))
            for name in ObjectiveMetrics.model_fields
        }
    )


def _count_missing(replicas: Sequence[ReplicaResult]) -> dict[MissingEvidenceKind, int]:
    counts = dict.fromkeys(MISSING_EVIDENCE_KINDS, 0)
    for replica in replicas:
        for output in replica.outputs:
            for entry in output.missing_evidence:
                counts[entry.kind] += 1
    return counts


def _judge(
    run: RunDirectory, file: str, axes: Sequence[str], scorer: Scorer, comparable: bool
) -> tuple[OutputStatus, dict[str, float] | None]:
    if not comparable:
        # A recorded fault means nothing is compared, though the decoded image is retained.
        return "evaluator_failed_with_image", None
    if not (run.path / file).is_file():
        return "evaluator_failed_without_image", None
    try:
        return "scored", _score(scorer, run.path / file, axes)
    except ScoringError:
        return "evaluator_failed_with_image", None


def _replica_result(
    replica: ReplicaEvidence, outputs: Sequence[OutputResult], faults: dict[str, str]
) -> ReplicaResult:
    fault = replica.failure
    if fault is not None:
        faults[str(replica.index)] = fault.message
    return ReplicaResult(
        replica_index=replica.index,
        seeds=replica.seeds,
        outputs=tuple(outputs),
        graph_sha256=replica.graph_sha256,
        failure=None if fault is None else ManifestFailure(phase=fault.phase, code=fault.code),
    )


def _score(scorer: Scorer, image: Path, axes: Sequence[str]) -> dict[str, float]:
    row = scorer.score(image, axes)
    if set(row) != set(axes):
        raise ScoringError("The scorer did not return exactly the requested axes.")
    return {name: row[name] for name in axes}


def _blends(rows: Sequence[Mapping[str, float]], weights: Mapping[str, float]) -> list[float]:
    total = sum(weights.values())
    return [sum(weights[name] / total * row[name] for name in weights) for row in rows]


def _aggregate(
    rows: Sequence[Mapping[str, float]], weights: Mapping[str, float]
) -> dict[str, float]:
    medians = {name: float(median(row[name] for row in rows)) for name in weights}
    blends = _blends(rows, weights)
    return {
        **medians,
        "weighted_blend": float(median(blends)),
        "weighted_blend_std": float(pstdev(blends)),
    }


def _instability(
    rows: Sequence[Mapping[str, float]],
    weights: Mapping[str, float],
    total: int,
    threshold: float,
) -> dict[str, Any]:
    blends = sorted(_blends(rows, weights))
    spread = blends[-1] - blends[0]
    half = len(blends) // 2
    gap = blends[len(blends) - half] - blends[half - 1]
    return {
        "std": float(pstdev(blends)),
        "range": spread,
        "scored": len(rows),
        "total": total,
        "worst_axis_spread": max(float(pstdev(row[name] for row in rows)) for name in weights),
        "bimodal": spread > 0 and gap > threshold * spread,
    }
