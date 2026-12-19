"""The records one evaluation run leaves: the runner's evidence, the status file and the manifest.

These are the shapes consumers read from the output root and the runner hands the evaluator.
They carry a layout version and change additively only after the first release.
"""

from __future__ import annotations

import json
from typing import Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    TypeAdapter,
    ValidationError,
    model_serializer,
)

from comfy_opt.core.errors import ComfyOptError

LAYOUT_VERSION = 1
EVALUATOR_FAILED = "evaluator_failed"

type Phase = Literal["submit", "runtime", "unreachable", "decode", "mcp"]
type EvaluatorKind = Literal["stub", "pipeline"]
type RunState = Literal["running", "complete", "failed"]
type Detection = Literal["present", "absent", "not_judged"]
DETECTIONS: tuple[Detection, ...] = get_args(Detection.__value__)
type OutputStatus = Literal[
    "scored",
    "render_failed",
    "evaluator_failed_with_image",
    "evaluator_failed_without_image",
    "missing",
]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ExecutionIdentity(_Record):
    """The identifiers optimus assigned to one optimization execution: the run and experiment are
    stable across repairs and every execution of an experiment is its own attempt. Recorded as
    given, never read back from a directory name."""

    run_id: str
    experiment_id: str
    attempt_id: str


class _ExecutionRecord(_Record):
    """A record that names the optimus execution it belongs to. `execution` is set for an
    optimization execution, where `run_id` is the optimus run id, and is left out of the written
    file otherwise so standalone files stay as they were."""

    execution: ExecutionIdentity | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_execution(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("execution") is None:
            data.pop("execution", None)
        return data


class Failure(_Record):
    """Why a run failed. `phase` is set for a ComfyUI-side fault and absent for a local one."""

    phase: Phase | None = None
    code: str | None = None
    message: str
    node_id: str | None = None


UNFINISHED_CODE = "unfinished"
"""The code of the failure a journal's evidence carries until its execution settles it."""


class ReferenceRecord(_Record):
    """One bound reference image: the slot it fed and the name ComfyUI stored it under."""

    slot: str
    node_id: str
    image: str
    sha256: str
    uploaded_as: str


class OutputEvidence(_Record):
    """One expected output slot, raw. `file` is relative to the run directory."""

    node_id: str
    output_index: int
    file: str | None = None
    sha256: str | None = None
    decoded: bool = False
    width: int | None = None
    height: int | None = None
    error: str | None = None
    missing: bool = False
    unlisted: bool = False
    """The server's final listing for the finished job holds nothing for this saver, and no earlier
    listing or fetch of it was recorded: a terminal gap, unlike a fetch that did not finish."""
    rendered_run_id: str | None = None
    """The run that rendered this file, when it is not the run being evaluated (re-scoring)."""


class ReplicaEvidence(_Record):
    """One replica's raw evidence. `graph_sha256` is the hash of the graph this replica
    submitted; `failure` is a replica-level fault that left the other replicas to run."""

    index: int
    seeds: dict[str, int]
    outputs: tuple[OutputEvidence, ...]
    graph_sha256: str | None = None
    failure: Failure | None = None
    prompt_id: str | None = None
    """The job the server acknowledged for this replica, when it did."""


type SeedLabel = Literal["goal_pinned", "clamped_for_isolation", "random", "no_seed_inputs"]
type SeedSource = Literal["goal_pin", "surface", "random", "none"]
type SeedDetection = Literal["catalog", "names_only"]


class SeedStrategy(_Record):
    """How the run's seed inputs were set: the label and where the values came from."""

    label: SeedLabel
    source: SeedSource


class SourceRun(_Record):
    """The run a re-scoring copied its outputs from. `path` is as the operator named it, and
    `graph_sha256` is `None` when the source recorded none."""

    run_id: str
    path: str
    graph_sha256: str | None = None


class RunEvidence(_ExecutionRecord):
    """Everything the runner observed, uninterpreted. `logs` is `None` when the server gave
    none and `""` when it gave an empty capture."""

    run_id: str
    run_dir: str
    graph_sha256: str | None
    prompt_id: str | None
    replicas: tuple[ReplicaEvidence, ...]
    references: tuple[ReferenceRecord, ...]
    failure: Failure | None
    logs: str | None
    seed_strategy: SeedStrategy | None = None
    seed_detection: SeedDetection | None = None
    source_run: SourceRun | None = None
    planned: int | None = None
    """How many replicas the execution planned; `None` when the record does not say."""

    @property
    def comparable(self) -> bool:
        """At least one output decoded cleanly, and either no failure was recorded or the run is
        a settled partial: every planned replica was tried and the last one's rejection is the
        only failure."""
        if not any(o.decoded and not o.missing for r in self.replicas for o in r.outputs):
            return False
        return self.failure is None or self.settled_partial

    @property
    def settled_partial(self) -> bool:
        """Whether the run-level failure is the rejection of the last planned replica, every
        earlier replica was accepted, and each output without a retained file has a terminal
        reason (a runtime error, a final listing without the saver, or that rejection). A
        rejection that stopped later replicas, or any gap nothing explains, is not partial."""
        failure = self.failure
        if failure is None or (failure.phase, failure.code) != ("submit", "comfy_rejected"):
            return False
        ordered = sorted(self.replicas, key=lambda r: r.index)
        if self.planned is None or [r.index for r in ordered] != list(range(self.planned)):
            return False
        *accepted, rejected = ordered
        if rejected.prompt_id is not None or any(r.prompt_id is None for r in accepted):
            return False
        return all(
            o.file is not None and not o.missing
            or (r.failure is not None and r.failure.phase == "runtime")
            or o.unlisted
            for r in accepted
            for o in r.outputs
        )

    def to_artifacts(self) -> dict[str, str]:
        """The string-valued artifact bag of optimus's `RunnerOutput`, one JSON value per key:
        `run`, `replicas`, and `comfy_error` only when a failure was recorded.

        `run` holds everything except the replicas and the logs (which travel on stdout)."""
        bag = {
            "run": self.model_dump_json(exclude={"replicas", "logs"}),
            "replicas": _REPLICAS.dump_json(self.replicas).decode(),
        }
        if self.failure is not None:
            bag["comfy_error"] = self.failure.model_dump_json()
        return bag

    @classmethod
    def from_artifacts(cls, artifacts: dict[str, str], logs: str | None) -> RunEvidence:
        """The single reading site of `to_artifacts`; a bag that lacks `run` or `replicas`
        raises `internal_error`."""
        try:
            head = json.loads(artifacts["run"])
            head["replicas"] = json.loads(artifacts["replicas"])
            head["logs"] = logs
            return cls.model_validate(head)
        except (KeyError, ValueError, TypeError, ValidationError) as error:
            raise ComfyOptError(
                "internal_error",
                "The runner's artifact bag is missing or malformed.",
                {"cause": type(error).__name__},
            ) from error


type ReceiptState = Literal["intent", "accepted", "rejected", "unknown"]


class Receipt(_Record):
    """What one replica's submission is known to have done. `intent` is written before the one
    enqueue and stays when the process ends there; `unknown` is an enqueue that raised without
    saying whether the server took it, and `accepted` holds the job the server acknowledged."""

    replica: int
    graph_sha256: str
    state: ReceiptState
    prompt_id: str | None = None
    completed: bool = False
    """The server answered for the accepted job, however it ended. An accepted job that never
    answered has no known completion."""


class ExecutionJournal(_ExecutionRecord):
    """The durable account of one execution, written to its run directory step by step: a receipt
    for each replica before and after its submission and, last, the evidence the run produced. It
    is evidence in its own right, readable with no service and before any assessment."""

    layout_version: int = LAYOUT_VERSION
    run_id: str
    replicas: int
    """The replicas the execution was to run, and `expected` the saver nodes each was to fill."""
    expected: tuple[str, ...]
    receipts: tuple[Receipt, ...] = ()
    evidence: RunEvidence | None = None


_REPLICAS: TypeAdapter[tuple[ReplicaEvidence, ...]] = TypeAdapter(tuple[ReplicaEvidence, ...])


class RunStatus(_ExecutionRecord):
    layout_version: int = LAYOUT_VERSION
    run_id: str
    state: RunState
    started_at: str
    updated_at: str
    failure: Failure | None = None


class OutputIdentity(_Record):
    run_id: str
    replica_index: int
    node_id: str
    output_index: int


type CheckStatus = Literal["passed", "failed", "unverified"]


class ObjectiveMetrics(_Record):
    """The five objective measures of one decoded image, or their medians across a run.

    Luminance values are in [0, 1]; `sharpness` is the variance of the Laplacian of that
    luminance; the clipped values are fractions of pixels."""

    sharpness: float
    luminance_mean: float
    luminance_std: float
    clipped_dark: float
    clipped_bright: float


type MissingEvidenceKind = Literal[
    "replica_failed",
    "analyst_not_configured",
    "analyst_unavailable",
    "analyst_malformed",
    "not_judged",
]
MISSING_EVIDENCE_KINDS: tuple[MissingEvidenceKind, ...] = get_args(MissingEvidenceKind.__value__)


class CheckResult(_Record):
    """One output check. `reason` is set only for an `unverified` check, and is one of
    `MissingEvidenceKind` other than `replica_failed`."""

    name: str
    status: CheckStatus
    reason: MissingEvidenceKind | None = None


class CheckAggregate(_Record):
    """One check over every expected output, each dedupe-group member counted: `failed` when any
    output failed, else `unverified` when any was unverified, else `passed`."""

    status: CheckStatus
    passed: int
    failed: int
    unverified: int


class MissingEvidence(_Record):
    """One piece of evidence an output lacks. `target` names a goal axis or element, and is
    `None` for an entry about the whole output."""

    kind: MissingEvidenceKind
    target: str | None = None


class OutputResult(_Record):
    identity: OutputIdentity
    status: OutputStatus
    file: str | None = None
    sha256: str | None = None
    decoded: bool = False
    width: int | None = None
    height: int | None = None
    scores: dict[str, float] | None = None
    detections: dict[str, Detection] | None = None
    checks: tuple[CheckResult, ...] = ()
    dedupe_group: int | None = None
    metrics: ObjectiveMetrics | None = None
    missing_evidence: tuple[MissingEvidence, ...] = ()


class EvaluatorComponents(_Record):
    """Identifiers of the parts of the evaluator pipeline; never a URL, key or free text."""

    analyst: str
    analyst_model: str | None
    analyst_prompt_version: str | None
    metrics: str


class EvaluatorInfo(_Record):
    """Which evaluator wrote a manifest."""

    version: str
    kind: EvaluatorKind
    components: EvaluatorComponents


class AnalystSkipped(_Record):
    """Why no analyst ran: it was not configured, or the variable holding its key was unset or
    empty (`variable` names it, never its value)."""

    reason: Literal["analyst_not_configured", "analyst_key_missing"]
    variable: str | None = None


class ManifestFailure(_Record):
    """The numeric-side face of a failure; its message lives in `ResultsManifest.prose`."""

    phase: Phase | None = None
    code: str | None = None


class ReplicaResult(_Record):
    replica_index: int
    seeds: dict[str, int]
    outputs: tuple[OutputResult, ...]
    graph_sha256: str | None = None
    failure: ManifestFailure | None = None


class ResultsManifest(_ExecutionRecord):
    """`manifest.json`. Everything outside `prose` is numbers, identities and statuses; a reader
    that must not see free text reads the rest."""

    layout_version: int = LAYOUT_VERSION
    run_id: str
    state: Literal["complete", "failed"]
    graph_sha256: str | None
    evaluator: EvaluatorInfo
    replicas: tuple[ReplicaResult, ...]
    aggregates: dict[str, float]
    references: tuple[ReferenceRecord, ...]
    failure: ManifestFailure | None
    prose: dict[str, Any]
    seed_strategy: SeedStrategy | None = None
    seed_detection: SeedDetection | None = None
    metrics: ObjectiveMetrics | None = None
    missing_evidence: dict[MissingEvidenceKind, int] = Field(default_factory=dict)
    analyst_skipped: AnalystSkipped | None = None
    checks: dict[str, CheckAggregate] = Field(default_factory=dict)
    source_run: SourceRun | None = None
