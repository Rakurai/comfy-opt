"""A retained execution read back from its leaf, and measured again without running it again.

An execution leaves `execution.json` (the platform's journal: receipts, then evidence) and its
images in the leaf Optimus assigned, `<project>/clo/output/<iteration>/<attempt>`. `read` opens
that leaf with no checkout, service or evaluator and checks every retained image against the
digest recorded when it was fetched, so a missing or altered file is reported as such and nothing
is rewritten from what is found.

`assess` measures the verified images with a caller's criteria and analyst. Each assessment claims
its own directory under the leaf and holds the criteria, the evaluator's manifest and the exact
bytes its analyst was shown. Nothing already retained is written, an assessment identity is never
reused, and a gap in the evidence stays a gap in the result. `assessments` reads them back.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from comfy_opt.core.goal import Goal
from comfy_opt.core.result_mapping import ResultMapping, map_evaluation
from comfy_opt.core.run_files import MANIFEST_FILE, RunDirectory, validate_run_id
from comfy_opt.core.run_record import (
    ExecutionIdentity,
    ExecutionJournal,
    Failure,
    OutputEvidence,
    Receipt,
    ReplicaEvidence,
    ResultsManifest,
    RunEvidence,
)
from comfy_opt.domain_run import Outcome, outcome_of
from comfy_opt.evaluator import MediaCritic, evaluate_goal
from comfy_opt.runner import JOURNAL_FILE, missing_slots

OUTPUT_ROOT = ("clo", "output")
"""Where Optimus assigns leaves, under the original project."""


class RetainedError(Exception):
    """The leaf cannot be read as the attempt asked for, or an assessment cannot be made."""


type SlotStatus = Literal["verified", "missing", "altered", "gap"]


@dataclass(frozen=True)
class Slot:
    """One expected output as the retained bytes stand now.

    `verified` is a decoded file whose bytes match the recorded digest; `gap` is an output never
    retained (or retained undecodable); `missing` and `altered` are retained files whose bytes are
    gone or no longer match. `sha256` is always the recorded digest, never the file's now. `file`
    is relative to the project."""

    node_id: str
    output_index: int
    replica: int
    file: str | None
    path: Path | None
    sha256: str | None
    width: int | None
    height: int | None
    status: SlotStatus


@dataclass(frozen=True)
class Retained:
    """One attempt as its leaf records it. `state` is how it ended by the platform's own receipts:
    `uncertain` means a submission or a job's end cannot be established."""

    state: Outcome
    leaf: Path
    identity: ExecutionIdentity
    receipts: tuple[Receipt, ...]
    evidence: RunEvidence
    slots: tuple[Slot, ...]

    @property
    def failure(self) -> str | None:
        return None if self.evidence.failure is None else self.evidence.failure.message


def leaf_of(project: Path, iteration_id: str, attempt_id: str) -> Path:
    parts = (validate_run_id(part) for part in (iteration_id, attempt_id))
    return project.joinpath(*OUTPUT_ROOT, *parts)


def read(
    project: Path, *, operation_id: str, iteration_id: str, attempt_id: str
) -> Retained:
    """The attempt's leaf, which must hold the journal of exactly these identities: a journal
    copied from another attempt is not this attempt's history."""
    leaf = leaf_of(project, iteration_id, attempt_id)
    try:
        journal = ExecutionJournal.model_validate_json((leaf / JOURNAL_FILE).read_text("utf-8"))
    except (OSError, ValidationError):
        raise RetainedError(
            f"The project holds no readable execution {operation_id}/{iteration_id}/{attempt_id}."
        ) from None
    held = journal.execution
    if held is None or (held.run_id, held.experiment_id, held.attempt_id) != (
        operation_id, iteration_id, attempt_id,
    ):  # fmt: skip
        named = "none" if held is None else f"{held.run_id}/{held.experiment_id}/{held.attempt_id}"
        raise RetainedError(
            f"The journal held for {operation_id}/{iteration_id}/{attempt_id} belongs to {named}."
        )
    evidence = journal.evidence or _unfinished(leaf, journal)
    return Retained(
        state=outcome_of(journal.replicas, evidence, journal.receipts),
        leaf=leaf,
        identity=held,
        receipts=journal.receipts,
        evidence=evidence,
        slots=_slots(project, leaf, journal, evidence),
    )


def _unfinished(leaf: Path, journal: ExecutionJournal) -> RunEvidence:
    """The evidence of an execution that ended before it could write any: every slot a gap."""
    empty = tuple(
        ReplicaEvidence(index=r.replica, seeds={}, outputs=missing_slots(list(journal.expected)),
                        graph_sha256=r.graph_sha256, prompt_id=r.prompt_id)
        for r in journal.receipts
    )  # fmt: skip
    return RunEvidence(
        run_id=journal.run_id,
        run_dir=str(leaf),
        graph_sha256=None,
        prompt_id=None,
        replicas=empty,
        references=(),
        failure=Failure(message="the execution ended before it recorded its evidence"),
        logs=None,
        execution=journal.execution,
    )


def _slots(
    project: Path, leaf: Path, journal: ExecutionJournal, evidence: RunEvidence
) -> tuple[Slot, ...]:
    kept = {replica.index: replica for replica in evidence.replicas}
    slots: list[Slot] = []
    for index in range(journal.replicas):
        replica = kept.get(index)
        outputs = replica.outputs if replica else missing_slots(list(journal.expected))
        slots.extend(_slot(project, leaf, index, output) for output in outputs)
    return tuple(slots)


def _slot(project: Path, leaf: Path, replica: int, output: OutputEvidence) -> Slot:
    status: SlotStatus = "gap"
    path: Path | None = None
    file: str | None = None
    if output.file is not None and not output.missing:
        path = leaf / output.file
        if (leaf / output.file).resolve().is_relative_to(leaf.resolve()):
            file = path.relative_to(project).as_posix()
            status = _verify(path, output)
        else:  # a record that points outside the attempt is not evidence of a retained file
            path = None
            status = "altered"
    return Slot(
        node_id=output.node_id,
        output_index=output.output_index,
        replica=replica,
        file=file,
        path=path,
        sha256=output.sha256,
        width=output.width,
        height=output.height,
        status=status,
    )


def _verify(path: Path, output: OutputEvidence) -> SlotStatus:
    try:
        found = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"
    if output.sha256 is None or found != output.sha256:
        return "altered"
    return "verified" if output.decoded else "gap"


ASSESSMENTS_DIR = "assessments"
"""Under an attempt's leaf, one directory per assessment identity."""

IMAGES_DIR = "images"
"""Under an assessment's directory, the verified bytes its analyst was shown."""

ASSESSMENT_FILE = "assessment.json"
"""An assessment's identities and criteria, beside the evaluator's manifest."""


class _Assessed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    assessment_id: str
    operation_id: str
    iteration_id: str
    attempt_id: str
    criteria: Goal
    """The whole goal as given, so every axis keeps its weight."""


@dataclass(frozen=True)
class Assessment:
    """One assessment as the leaf holds it: `manifest` is the evaluator's own record (evaluator
    identity and version, each output's digest, scores or missing evidence) and `result` the
    native numbers and constraint verdicts optimus reads from it."""

    assessment_id: str
    operation_id: str
    iteration_id: str
    attempt_id: str
    criteria: Goal
    manifest: ResultsManifest
    result: ResultMapping


def assess(
    project: Path,
    *,
    assessment_id: str,
    criteria: Goal,
    critic: MediaCritic,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
) -> Assessment:
    """Measure the attempt's retained images with `critic` under `criteria`, or refuse.

    An attempt the project does not hold, or an assessment identity already used under it, refuses
    before the critic is asked anything. Only a slot whose retained bytes still match its recorded
    digest is shown to the critic; every other slot is missing evidence.
    """
    attempt = read(
        project, operation_id=operation_id, iteration_id=iteration_id, attempt_id=attempt_id
    )
    held = tuple(_held(slot) for slot in attempt.slots)
    run = RunDirectory.claim(attempt.leaf / ASSESSMENTS_DIR / validate_run_id(assessment_id))
    run.write_record(
        ASSESSMENT_FILE,
        _Assessed(
            assessment_id=assessment_id,
            operation_id=operation_id,
            iteration_id=iteration_id,
            attempt_id=attempt_id,
            criteria=criteria,
        ),
    )
    outputs: dict[int, list[OutputEvidence]] = {}
    for number, (slot, data) in enumerate(zip(attempt.slots, held, strict=True)):
        outputs.setdefault(slot.replica, []).append(
            OutputEvidence(
                node_id=slot.node_id,
                output_index=slot.output_index,
                file=_keep(run, number, slot, data),
                sha256=slot.sha256,
                decoded=True,
                width=slot.width,
                height=slot.height,
            )
            if data is not None
            else OutputEvidence(node_id=slot.node_id, output_index=slot.output_index, missing=True)
        )
    seeds = {r.index: r.seeds for r in attempt.evidence.replicas}
    replicas = tuple(
        ReplicaEvidence(index=index, seeds=dict(seeds.get(index, {})), outputs=tuple(found))
        for index, found in sorted(outputs.items())
    )
    evaluate_goal(
        criteria,
        RunEvidence(
            run_id=assessment_id,
            run_dir=str(run.path),
            graph_sha256=attempt.evidence.graph_sha256,
            prompt_id=attempt.evidence.prompt_id,
            replicas=replicas,
            references=(),
            failure=attempt.evidence.failure,
            logs=None,
        ),
        critic,
    )
    return _read_assessment(run.path, project, (operation_id, iteration_id, attempt_id))


def _held(slot: Slot) -> bytes | None:
    """The slot's bytes, read once now, when they still match the recorded digest."""
    if slot.status != "verified" or slot.path is None:
        return None
    try:
        data = slot.path.read_bytes()
    except OSError:
        return None
    return data if hashlib.sha256(data).hexdigest() == slot.sha256 else None


def _keep(run: RunDirectory, number: int, slot: Slot, data: bytes | None) -> str | None:
    """Keep the verified bytes in the assessment's own directory, so the analyst is shown exactly
    them and the record can be checked against them later; the name relative to that directory."""
    if data is None:
        return None
    name = f"{IMAGES_DIR}/{number}{slot.path.suffix if slot.path else ''}"
    (run.path / IMAGES_DIR).mkdir(exist_ok=True)
    (run.path / name).write_bytes(data)
    return name


def assessments(
    project: Path, *, operation_id: str, iteration_id: str, attempt_id: str
) -> tuple[Assessment, ...]:
    """Every finished assessment of the attempt, from the leaf alone."""
    attempt = read(
        project, operation_id=operation_id, iteration_id=iteration_id, attempt_id=attempt_id
    )
    return tuple(
        _read_assessment(directory, project, (operation_id, iteration_id, attempt_id))
        for directory in sorted((attempt.leaf / ASSESSMENTS_DIR).glob("*"))
        if (directory / MANIFEST_FILE).is_file()
    )


def _read_assessment(directory: Path, project: Path, attempt: Sequence[str]) -> Assessment:
    """One assessment, refused unless its records name this directory and this attempt and every
    image it kept still matches its recorded digest, so a copied or edited record is not read as
    another observation."""
    held = _Assessed.model_validate_json((directory / ASSESSMENT_FILE).read_text("utf-8"))
    manifest = ResultsManifest.model_validate_json((directory / MANIFEST_FILE).read_text("utf-8"))
    named = (held.operation_id, held.iteration_id, held.attempt_id)
    if (
        held.assessment_id != directory.name
        or manifest.run_id != directory.name
        or named != tuple(attempt)
    ):
        raise RetainedError(
            f"The assessment in {directory.name} records {held.assessment_id!r} of "
            f"{'/'.join(named)}, not this attempt's {directory.name!r}."
        )
    for replica in manifest.replicas:
        for output in replica.outputs:
            if output.file is not None and not _kept(directory, output.file, output.sha256):
                raise RetainedError(
                    f"The assessment {directory.name} no longer holds the image it scored "
                    f"for node {output.identity.node_id}."
                )
    return Assessment(
        assessment_id=held.assessment_id,
        operation_id=held.operation_id,
        iteration_id=held.iteration_id,
        attempt_id=held.attempt_id,
        criteria=held.criteria,
        manifest=manifest,
        result=map_evaluation(manifest, directory.relative_to(project).as_posix()),
    )


def _kept(directory: Path, file: str, sha256: str | None) -> bool:
    path = (directory / file).resolve()
    if sha256 is None or not path.is_relative_to(directory.resolve()):
        return False
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha256
    except OSError:
        return False
