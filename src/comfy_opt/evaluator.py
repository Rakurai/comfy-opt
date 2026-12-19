"""The plugin evaluator (ADR-0017): score a run's evidence and write its manifest.

A `MediaCritic` judges each dedupe group of a comparable run against the goal's analyst view; with
no analyst the decoded outputs are measured and left unjudged. Objective metrics are measured here
for every decoded output. Never imports optimus; the adapter wraps `Evaluation` as
`EvaluationResult`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from statistics import median, pstdev
from typing import Any, Protocol

from PIL import Image

from comfy_opt.core.analysis import (
    AnalystMalformed,
    AnalystUnavailable,
    AnalystView,
    Critique,
    analyst_view,
)
from comfy_opt.core.goal import Goal, GoalElement
from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.objective_metrics import METRICS_VERSION, measure
from comfy_opt.core.output_checks import CHECK_KINDS, CheckKind, check_name
from comfy_opt.core.platform_schemas import DEFAULT_BIMODALITY_THRESHOLD
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_files import evidence_ref as evidence_reference
from comfy_opt.core.run_record import (
    EVALUATOR_FAILED,
    MISSING_EVIDENCE_KINDS,
    AnalystSkipped,
    CheckAggregate,
    CheckResult,
    CheckStatus,
    Detection,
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


@dataclass(frozen=True)
class AnalystIdentity:
    """What a critic records of itself: identifiers only, never a URL, key or free text."""

    kind: EvaluatorKind
    analyst: str
    analyst_model: str | None = None
    analyst_prompt_version: str | None = None


class MediaCritic(Protocol):
    @property
    def identity(self) -> AnalystIdentity:
        """The analyst this critic stands for, recorded in the manifest's evaluator."""
        ...

    def critique(self, image: Path, view: AnalystView) -> Critique:
        """A critique naming exactly the view's axes and elements, or raise `AnalystUnavailable`
        or `AnalystMalformed` once the critic has given up."""
        ...


@dataclass(frozen=True)
class Evaluation:
    aggregate_metrics: dict[str, float]
    details: dict[str, Any]
    manifest: ResultsManifest
    evidence_ref: str
    evaluator_version: str


NO_ANALYST = AnalystIdentity(kind="pipeline", analyst="none")


def evaluate_run(
    target: Path,
    evidence: RunEvidence,
    analyst: MediaCritic | AnalystSkipped,
    *,
    bimodality_threshold: float = DEFAULT_BIMODALITY_THRESHOLD,
    output_root: Path | None = None,
) -> Evaluation:
    """`evaluate_goal` under the goal `target`'s `goal.yaml` holds."""
    return evaluate_goal(
        load_goal(target),
        evidence,
        analyst,
        bimodality_threshold=bimodality_threshold,
        output_root=output_root,
    )


def evaluate_goal(
    goal: Goal,
    evidence: RunEvidence,
    analyst: MediaCritic | AnalystSkipped,
    *,
    bimodality_threshold: float = DEFAULT_BIMODALITY_THRESHOLD,
    output_root: Path | None = None,
) -> Evaluation:
    """Write the run's manifest, then its final status, and return the optimus-facing result.

    Every output whose retained file decodes is also measured (`objective_metrics`), whatever
    the run's state, and the manifest's `metrics` is the per-measure median over those outputs,
    each counted. Outputs with no decoded slot carry `replica_failed` missing evidence.
    Comparable evidence is judged with `analyst`, once per dedupe group (outputs with identical
    image bytes), from the group's first file; each member carries the group's scores and
    detections, and the critique is retained in `analysis/<group>.json`. A group whose critic
    gives up leaves its members unscored with `analyst_unavailable` or `analyst_malformed`
    missing evidence, and the other groups are still judged. An `AnalystSkipped` record stands
    for no analyst: decoded outputs are measured and left unjudged with `analyst_not_configured`
    missing evidence. Aggregates are the per-axis median across scored outputs, `weighted_blend`
    as the median of the output blends under the goal's normalized axis weights, and
    `weighted_blend_std`. A recorded run failure makes the run `failed`; so does a critic that
    scored nothing. An unjudged run is `complete` with empty aggregates. `bimodality_threshold` is
    the instability cutoff and `output_root` decides how the evidence reference is written.
    """
    axes = goal.axes
    run = RunDirectory.open(Path(evidence.run_dir), evidence.execution)
    comparable = evidence.comparable
    skipped = analyst if isinstance(analyst, AnalystSkipped) else None
    identity = NO_ANALYST if isinstance(analyst, AnalystSkipped) else analyst.identity
    evaluator = EvaluatorInfo(
        version=EVALUATOR_VERSION,
        kind=identity.kind,
        components=EvaluatorComponents(
            analyst=identity.analyst,
            analyst_model=identity.analyst_model,
            analyst_prompt_version=identity.analyst_prompt_version,
            metrics=METRICS_VERSION,
        ),
    )
    judge = _Judge(run, analyst, analyst_view(goal), comparable)
    specs = _check_specs(goal)

    replicas: list[ReplicaResult] = []
    errors: dict[str, str] = {}
    replica_faults: dict[str, str] = {}
    for replica in evidence.replicas:
        outputs: list[OutputResult] = []
        for raw in replica.outputs:
            outputs.append(_result(judge, specs, evidence.run_id, replica.index, raw))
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
    rejection = evidence.failure if evidence.settled_partial else None
    failure = None if rejection is not None else evidence.failure  # a gap, not a failed run
    if not rows and failure is None and skipped is None:
        failure = Failure(code=EVALUATOR_FAILED, message="No output could be scored.")
    weights = {a.name: a.weight for a in axes}
    aggregates = _aggregate(rows, weights) if rows else {}

    prose: dict[str, Any] = {"outputs": errors}
    if replica_faults:
        prose["replicas"] = replica_faults
    if judge.faults:
        prose["analysis"] = judge.faults
    stated = failure or rejection
    if stated is not None:
        prose["failure"] = stated.message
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
        analyst_skipped=skipped,
        checks=_aggregate_checks(specs, replicas),
        source_run=evidence.source_run,
        execution=evidence.execution,
    )
    run.write_manifest(manifest)
    if run.read_status().state == "running":
        # Progress is settled once. A run its execution already settled (the platform's own
        # `complete`, or the runner's `failed`) keeps the file as digested; the manifest alone
        # says how the measurement went.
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
    if skipped is not None:
        details["analyst_skipped"] = skipped.model_dump()
    if evidence.seed_strategy is not None:
        details["seed_strategy"] = evidence.seed_strategy.model_dump()
    if len(rows) >= 2:
        details["instability"] = _instability(rows, weights, total, bimodality_threshold)
    if failure is not None:
        details["failure"] = failure.model_dump()
    return Evaluation(
        aggregate_metrics=aggregates,
        details=details,
        manifest=manifest,
        evidence_ref=evidence_reference(run.path, output_root),
        evaluator_version=EVALUATOR_VERSION,
    )


def _slot(replica_index: int, node_id: str, output_index: int) -> str:
    return f"replica-{replica_index}/{node_id}-{output_index}"


def _check_specs(goal: Goal) -> tuple[tuple[str, str, CheckKind], ...]:
    """(check name, element name, kind) for each required then each forbidden element."""
    groups: dict[CheckKind, tuple[GoalElement, ...]] = {
        "required": goal.required_elements,
        "forbidden": goal.forbidden_elements,
    }
    return tuple(
        (check_name(kind, element.name), element.name, kind)
        for kind in CHECK_KINDS
        for element in groups[kind]
    )


_CHECK_REASONS: tuple[MissingEvidenceKind, ...] = (
    "analyst_not_configured",
    "analyst_unavailable",
    "analyst_malformed",
)


def _checks(
    specs: Sequence[tuple[str, str, CheckKind]], verdict: _Verdict
) -> tuple[CheckResult, ...]:
    """One check per spec from the group verdict; an output with no detections is unverified for
    the reason its whole-output analyst evidence gives, else `not_judged`."""
    detections = verdict.detections
    reason: MissingEvidenceKind = "not_judged"
    for entry in verdict.missing:
        if entry.target is None and entry.kind in _CHECK_REASONS:
            reason = entry.kind
    results: list[CheckResult] = []
    for name, element, kind in specs:
        found = None if detections is None else detections.get(element)
        if found is None or found == "not_judged":
            results.append(CheckResult(name=name, status="unverified", reason=reason))
        else:
            wanted = "present" if kind == "required" else "absent"
            results.append(
                CheckResult(name=name, status="passed" if found == wanted else "failed")
            )
    return tuple(results)


def _aggregate_checks(
    specs: Sequence[tuple[str, str, CheckKind]], replicas: Sequence[ReplicaResult]
) -> dict[str, CheckAggregate]:
    outputs = [o for r in replicas for o in r.outputs]
    aggregates: dict[str, CheckAggregate] = {}
    for name, _, _ in specs:
        found = [c.status for o in outputs for c in o.checks if c.name == name]
        passed, failed, unverified = (found.count(s) for s in ("passed", "failed", "unverified"))
        status: CheckStatus = (
            "failed" if failed else "unverified" if unverified else "passed"
        )
        aggregates[name] = CheckAggregate(
            status=status, passed=passed, failed=failed, unverified=unverified
        )
    return aggregates


def _result(
    judge: _Judge,
    specs: Sequence[tuple[str, str, CheckKind]],
    run_id: str,
    replica_index: int,
    raw: OutputEvidence,
) -> OutputResult:
    run = judge.run
    verdict: _Verdict
    metrics: ObjectiveMetrics | None = None
    group: int | None = None
    if raw.missing or raw.file is None:
        verdict = _Verdict("missing", missing=(MissingEvidence(kind="replica_failed"),))
    elif not raw.decoded:
        verdict = _Verdict("render_failed", missing=(MissingEvidence(kind="replica_failed"),))
    else:
        group = judge.groups.number(raw.sha256)
        known = judge.groups.verdicts.get(group) if group is not None else None
        if known is not None:
            verdict = known
        else:
            slot = _slot(replica_index, raw.node_id, raw.output_index)
            verdict = judge.judge(raw.file, group, slot)
            if group is not None:
                judge.groups.verdicts[group] = verdict
        metrics = _metrics(run, raw.file, group, judge.groups)
    return OutputResult(
        identity=OutputIdentity(
            run_id=raw.rendered_run_id or run_id,
            replica_index=replica_index,
            node_id=raw.node_id,
            output_index=raw.output_index,
        ),
        status=verdict.status,
        file=None if verdict.status == "missing" else raw.file,
        sha256=raw.sha256,
        decoded=raw.decoded,
        width=raw.width,
        height=raw.height,
        scores=None if verdict.scores is None else dict(verdict.scores),
        detections=None if verdict.detections is None else dict(verdict.detections),
        checks=_checks(specs, verdict),
        dedupe_group=group,
        metrics=metrics,
        missing_evidence=verdict.missing,
    )


@dataclass(frozen=True)
class _Verdict:
    """What judging one dedupe group's first member found, shared by every member."""

    status: OutputStatus
    scores: dict[str, float] | None = None
    detections: dict[str, Detection] | None = None
    missing: tuple[MissingEvidence, ...] = ()


class _Groups:
    """Dedupe groups in order of first appearance, with the verdict on each group's first member."""

    def __init__(self) -> None:
        self._numbers: dict[str, int] = {}
        self.verdicts: dict[int, _Verdict] = {}
        self.measures: dict[int, ObjectiveMetrics | None] = {}

    def number(self, sha256: str | None) -> int | None:
        if sha256 is None:
            return None
        return self._numbers.setdefault(sha256, len(self._numbers))


class _Judge:
    """Judges one dedupe group at a time with the run's analyst; `faults` collects the text of
    each critic failure by group, which belongs in the manifest's prose."""

    def __init__(
        self,
        run: RunDirectory,
        analyst: MediaCritic | AnalystSkipped,
        view: AnalystView,
        comparable: bool,
    ) -> None:
        self.run = run
        self.groups = _Groups()
        self.faults: dict[str, str] = {}
        self._analyst = analyst
        self._view = view
        self._comparable = comparable

    def judge(self, file: str, group: int | None, slot: str) -> _Verdict:
        if not self._comparable:
            # A recorded fault means nothing is compared, though the decoded image is retained.
            return _Verdict("evaluator_failed_with_image")
        if not (self.run.path / file).is_file():
            return _Verdict("evaluator_failed_without_image")
        analyst = self._analyst
        if isinstance(analyst, AnalystSkipped):
            return _Verdict(
                "evaluator_failed_with_image",
                missing=(MissingEvidence(kind="analyst_not_configured"),),
            )
        key = str(group) if group is not None else slot
        try:
            critique = analyst.critique(self.run.path / file, self._view)
        except (AnalystUnavailable, AnalystMalformed) as error:
            self.faults[key] = str(error)
            kind: MissingEvidenceKind = (
                "analyst_unavailable"
                if isinstance(error, AnalystUnavailable)
                else "analyst_malformed"
            )
            return _Verdict("evaluator_failed_with_image", missing=(MissingEvidence(kind=kind),))
        scores = {item.name: critique.axes[item.name].score for item in self._view.axes}
        if not all(isfinite(score) for score in scores.values()):
            # A score that is not a number is a reply the schema should have refused: nothing
            # in it is a measurement, so the group is judged as a malformed answer.
            self.faults[key] = "The analyst returned a score that is not a finite number."
            return _Verdict(
                "evaluator_failed_with_image",
                missing=(MissingEvidence(kind="analyst_malformed"),),
            )
        if group is not None:
            self.run.write_analysis(group, critique)
        detections = {name: finding.detection for name, finding in critique.elements.items()}
        return _Verdict(
            "scored",
            scores=scores,
            detections={item.name: detections[item.name] for item in self._view.elements},
            missing=tuple(
                MissingEvidence(kind="not_judged", target=item.name)
                for item in self._view.elements
                if detections[item.name] == "not_judged"
            ),
        )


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
