"""The records one evaluation run leaves: the runner's evidence, the status file and the manifest.

These are the shapes consumers read from the output root and the runner hands the evaluator.
They carry a layout version and change additively only after the first release.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

LAYOUT_VERSION = 1
EVALUATOR_FAILED = "evaluator_failed"

type Phase = Literal["submit", "runtime", "unreachable", "decode", "mcp"]
type RunState = Literal["running", "complete", "failed"]
type OutputStatus = Literal[
    "scored",
    "render_failed",
    "evaluator_failed_with_image",
    "evaluator_failed_without_image",
    "missing",
]


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Failure(_Record):
    """Why a run failed. `phase` is set for a ComfyUI-side fault and absent for a local one."""

    phase: Phase | None = None
    code: str | None = None
    message: str
    node_id: str | None = None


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


class ReplicaEvidence(_Record):
    index: int
    seeds: dict[str, int]
    outputs: tuple[OutputEvidence, ...]


class RunEvidence(_Record):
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

    @property
    def comparable(self) -> bool:
        """No failure was recorded and at least one output decoded cleanly."""
        raise NotImplementedError

    def to_artifacts(self) -> dict[str, str]:
        """The string-valued artifact bag of optimus's `RunnerOutput`, one JSON value per key:
        `run`, `replicas`, and `comfy_error` only when a failure was recorded."""
        raise NotImplementedError

    @classmethod
    def from_artifacts(cls, artifacts: dict[str, str], logs: str | None) -> RunEvidence:
        """The single reading site of `to_artifacts`; a bag that lacks `run` or `replicas`
        raises `internal_error`."""
        raise NotImplementedError


class RunStatus(_Record):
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


class CheckResult(_Record):
    name: str
    status: Literal["passed", "failed", "unverified"]


class OutputResult(_Record):
    identity: OutputIdentity
    status: OutputStatus
    file: str | None = None
    sha256: str | None = None
    decoded: bool = False
    width: int | None = None
    height: int | None = None
    scores: dict[str, float] | None = None
    checks: tuple[CheckResult, ...] = ()


class ReplicaResult(_Record):
    replica_index: int
    seeds: dict[str, int]
    outputs: tuple[OutputResult, ...]


class EvaluatorInfo(_Record):
    version: str
    kind: Literal["stub"]


class ManifestFailure(_Record):
    """The numeric-side face of a failure; its message lives in `ResultsManifest.prose`."""

    phase: Phase | None = None
    code: str | None = None


class ResultsManifest(_Record):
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
