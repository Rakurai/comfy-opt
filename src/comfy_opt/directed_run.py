"""The gate between an approved change and its submission: grant, recheck and exact graph.

`approve` records a person's or a scripted search's grant for one reviewed candidate. The grant's
scope, inputs, seeds, counts and budget come from the caller and are never read from the
candidate, so readiness alone authorizes nothing. `materialize` is the only way to a submittable
graph: it compares what is presented now with the grant, prepares the change again against the
files and bytes as they are now, and returns the exact graph with the approved seeds and the
reference images still to upload. Files, images and the node catalog are each read once, in that
preparation: what is returned is what was judged, whatever changes on disk or during discovery
afterwards. It touches no service but catalog discovery and writes nothing, so a refusal means
nothing was submitted. Operation, iteration and attempt identities are provisional and the grant
covers one replica.

`dispatch` then submits that graph at most once per attempt. It claims the attempt's directory in
the store exclusively by writing its record, writes `submitting` before the one enqueue and the
prompt ID before the first wait, so a restart knows how far the attempt got. Calling it again with
the same request, or `reopen`, only reads the record and queries a known job: it never enqueues.
A job the server cannot vouch for, or an enqueue whose acknowledgement was lost, is `uncertain`,
never retried; an explicit rejection is a `failed` attempt. New work uses a fresh operation,
iteration, attempt and grant: one operation is one submission, so the operation's own claim
refuses the same operation under another iteration or attempt.

The attempt's record is the durable evidence: the version (base commit and reviewed candidate), the
exact graph, the resolved controls, input digests, seeds, expected outputs and every retained slot
with its digest and dimensions, or the failure. `reopen` reads it with no checkout, service or
evaluator and checks each retained file against the recorded digest at the time it is read, so a
missing or altered file is reported as such and the record is never rewritten from what is found.

`assess` measures a retained attempt with a caller's criteria and analyst from the store alone: no
checkout, service or render. Each assessment claims its own directory under the attempt, holds the
criteria with their weights and the evaluator's manifest, and reads the verified retained images in
place. Nothing already retained is written, and an assessment identity is never reused.
`assessments` reads them back.
"""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import fcntl
import hashlib
import json
import os
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.change import (
    Blocker,
    Candidate,
    Difference,
    Prepared,
    RetainedImage,
    SetControl,
    prepare_materialization,
)
from comfy_opt.core.assembler import expected_outputs, graph_sha256, wire_references
from comfy_opt.core.catalog import CatalogSource
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import Goal
from comfy_opt.core.platform_schemas import DEFAULT_RUN_TIMEOUT_S
from comfy_opt.core.result_mapping import ResultMapping, map_evaluation
from comfy_opt.core.run_files import MANIFEST_FILE, RunDirectory, validate_run_id
from comfy_opt.core.run_record import (
    Failure,
    OutputEvidence,
    ReferenceRecord,
    ReplicaEvidence,
    ResultsManifest,
    RunEvidence,
)
from comfy_opt.core.seeds import detect_seed_inputs
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.evaluator import MediaCritic, evaluate_goal
from comfy_opt.runner import RunSource, collect_outputs, fault_of, missing_slots, outcome_failure

REPLICAS = 1
"""The replicas one grant covers."""


class Refusal(Exception):
    """Nothing was submitted: `objections` say why, in words a person or a search can act on."""

    def __init__(self, *objections: str) -> None:
        super().__init__("; ".join(objections))
        self.objections = objections


@dataclass(frozen=True)
class Approval:
    """What the caller granted. Each field is checked again when the grant is used."""

    operation_id: str
    iteration_id: str
    attempt_id: str
    base: str
    candidate: str
    """Digest of the reviewed candidate's complete difference."""
    scope: tuple[str, ...]
    inputs: Mapping[str, str]
    seeds: tuple[Mapping[str, int], ...]
    replicas: int
    outputs: int
    budget: int


@dataclass(frozen=True)
class Upload:
    """A reference image to upload and wire into `node_id` before submission."""

    slot: str
    node_id: str
    name: str
    """The file name to upload as."""
    content: bytes
    """The approved bytes, read once when the grant was checked: upload these, not the file."""
    sha256: str


@dataclass(frozen=True)
class Materialized:
    """The reviewed graph with the approved seeds; each upload's node still holds its template
    image until `wired` names the stored file."""

    approval: Approval
    graph: ApiWorkflow
    difference: Difference
    uploads: tuple[Upload, ...]

    def wired(self, stored: Mapping[str, str]) -> ApiWorkflow:
        """The graph to submit, given the stored file name of each upload's node."""
        return wire_references(self.graph, stored)


def approve(
    candidate: Candidate,
    *,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
    scope: Collection[str],
    inputs: Mapping[str, str],
    seeds: Sequence[Mapping[str, int]],
    replicas: int,
    outputs: int,
    budget: int,
) -> Approval:
    """The grant for `candidate` on the terms given. A candidate that objects or is blocked, or
    terms the gate cannot honour, raise `Refusal`."""
    found = [*candidate.objections, *(_blocked(b) for b in candidate.blockers)]
    found.extend(_terms(seeds, replicas, outputs, budget))
    if found:
        raise Refusal(*found)
    return Approval(
        operation_id=operation_id,
        iteration_id=iteration_id,
        attempt_id=attempt_id,
        base=candidate.base,
        candidate=_digest(candidate.difference),
        scope=_names(scope),
        inputs=dict(inputs),
        seeds=_seeds(seeds),
        replicas=replicas,
        outputs=outputs,
        budget=budget,
    )


def materialize(
    target: Path,
    source: CatalogSource,
    approval: Approval | None,
    *,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
    scope: Collection[str],
    inputs: Mapping[str, str],
    seeds: Sequence[Mapping[str, int]],
    replicas: int,
    outputs: int,
    budget: int,
    edits: Sequence[SetControl] = (),
    platform_policy: Mapping[str, Any] | None = None,
    project: Path | None = None,
    retained: Mapping[str, RetainedImage] | None = None,
) -> Materialized:
    """The exact graph `approval` covers, or `Refusal`.

    The request (identities, scope, inputs, seeds, counts, budget) must equal the grant. The
    change is then prepared again from `target`'s files and bytes as they are now, so a moved
    base, a changed or lost image, a lost resource, a different edit or any new objection refuses.
    The grant is never widened by what is found.
    """
    if approval is None:
        raise Refusal("No approval covers this submission.")
    asked = Approval(
        operation_id=operation_id,
        iteration_id=iteration_id,
        attempt_id=attempt_id,
        base=approval.base,
        candidate=approval.candidate,
        scope=_names(scope),
        inputs=dict(inputs),
        seeds=_seeds(seeds),
        replicas=replicas,
        outputs=outputs,
        budget=budget,
    )
    found = [
        f"The {field} presented differs from the approved {field}."
        for field in ("operation_id", "iteration_id", "attempt_id", *_TERMS)
        if getattr(asked, field) != getattr(approval, field)
    ]
    if found:
        raise Refusal(*found)
    prepared = prepare_materialization(
        target,
        source,
        scope=approval.scope,
        platform_policy=platform_policy,
        inputs=approval.inputs,
        base=approval.base,
        edits=edits,
        project=project,
        retained=retained,
    )
    candidate = prepared.candidate
    found = [*candidate.objections, *(_blocked(b) for b in candidate.blockers)]
    if not found and _digest(candidate.difference) != approval.candidate:
        found.append("The change is not the reviewed candidate: review it again.")
    if found:
        raise Refusal(*found)
    uploads = _uploads(prepared, approval.inputs)
    seeded = _seeded(prepared, approval)
    found = _outputs(prepared.graph, approval)
    if found:
        raise Refusal(*found)
    return Materialized(approval, seeded, candidate.difference, uploads)


_TERMS = ("scope", "inputs", "seeds", "replicas", "outputs", "budget")


def _terms(
    seeds: Sequence[Mapping[str, int]], replicas: int, outputs: int, budget: int
) -> list[str]:
    found: list[str] = []
    if replicas != REPLICAS:
        found.append(f"One grant covers {REPLICAS} replica; {replicas} were asked for.")
    if len(seeds) != replicas:
        found.append("The grant needs one set of seeds for each replica.")
    if any(
        isinstance(value, bool) or not isinstance(value, int)
        for replica in seeds
        for value in replica.values()
    ):
        found.append("A seed must be an integer.")
    if outputs < 1:
        found.append("The grant must expect at least one output.")
    if budget < replicas:
        found.append("The budget does not cover one submission for each replica.")
    return found


def _blocked(blocker: Blocker) -> str:
    where = f" of node {blocker.node_id}" if blocker.node_id else ""
    match blocker.kind:
        case "missing_image":
            return f"The reference image for slot {blocker.slot}{where} is missing or changed."
        case "missing_resource":
            return f"A resource the input {blocker.key}{where} names is not installed."
        case "discovery_failed":
            return "The installed nodes could not be read, so no resource was checked."


def _uploads(prepared: Prepared, approved: Mapping[str, str]) -> tuple[Upload, ...]:
    """The bound images as judged; refuses unless each one's bytes are the approved ones."""
    uploads: list[Upload] = []
    for reference in prepared.references:
        digest = hashlib.sha256(reference.content).hexdigest()
        if approved.get(reference.slot) != digest:
            raise Refusal(f"The reference image for slot {reference.slot} is not the approved one.")
        name = PurePosixPath(reference.image).name
        uploads.append(Upload(reference.slot, reference.node_id, name, reference.content, digest))
    if {u.slot for u in uploads} != approved.keys():
        raise Refusal("The bound reference images are not the approved inputs.")
    return tuple(uploads)


def _seeded(prepared: Prepared, approval: Approval) -> ApiWorkflow:
    """The judged graph with the approved seed of the one replica. The caller resolved every seed
    and none is drawn here, so a literal 0 is a seed like any other. Refuses unless the approved
    seeds are exactly the graph's seed inputs and leave every declared pin as pinned. The graph is
    copied, so the committed version's own seed values are never what is submitted or changed."""
    if prepared.catalog is None:
        raise Refusal(_blocked(Blocker(kind="discovery_failed")))
    wanted, _ = detect_seed_inputs(prepared.graph, prepared.catalog)
    (seeds,) = approval.seeds
    if set(seeds) != set(wanted):
        raise Refusal(
            f"The approved seeds name {sorted(seeds)}, but the graph's seed inputs are "
            f"{sorted(wanted)}."
        )
    pinned = {f"{pin.node_id}.{pin.key}": pin.value for pin in prepared.pins}
    held = [name for name, value in seeds.items() if name in pinned and pinned[name] != value]
    if held:
        raise Refusal(
            f"{prepared.pins_file} pins {sorted(held)}, so the approved seed cannot replace it."
        )
    seeded: ApiWorkflow = copy.deepcopy(prepared.graph)
    for name, value in seeds.items():
        node_id, key = name.split(".", 1)
        seeded[node_id]["inputs"][key] = value
    return seeded


def _outputs(graph: ApiWorkflow, approval: Approval) -> list[str]:
    count = len(expected_outputs(graph))
    if count == approval.outputs:
        return []
    return [f"The graph saves {count} outputs, but the grant expects {approval.outputs}."]


def _names(scope: Collection[str]) -> tuple[str, ...]:
    return tuple(sorted(scope))


def _seeds(seeds: Sequence[Mapping[str, int]]) -> tuple[Mapping[str, int], ...]:
    return tuple(dict(replica) for replica in seeds)


def _digest(difference: Difference) -> str:
    text = json.dumps(difference.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


RECORD_FILE = "dispatch.json"
"""The attempt's record, in its directory `<store>/<operation>/<iteration>/<attempt>`."""

OPERATION_FILE = "operation.json"
"""The operation's claim, in `<store>/<operation>`: the one iteration and attempt it may run."""

type Phase = Literal["claimed", "submitting", "acknowledged", "completed", "failed"]
type State = Literal["completed", "failed", "uncertain"]


class _Attempt(BaseModel):
    """What survives a restart of one attempt. Written whole and atomically at each step."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    phase: Phase
    operation_id: str
    iteration_id: str
    attempt_id: str
    request_sha256: str
    """Digest of the grant and the reviewed graph: a replay must present the same."""
    base: str
    """The version the change was made against."""
    candidate: str
    """Digest of the reviewed candidate's difference, as approved."""
    controls: dict[str, Any]
    """`"<node>.<key>"` to the value the submitted graph holds for every control the change set."""
    expected: tuple[str, ...]
    inputs: dict[str, str]
    seeds: dict[str, int]
    references: tuple[ReferenceRecord, ...] = ()
    graph_sha256: str | None = None
    """The graph as enqueued, with the stored reference names; set before the enqueue."""
    prompt_id: str | None = None
    failure: Failure | None = None
    outputs: tuple[OutputEvidence, ...] = ()


@dataclass(frozen=True)
class Slot:
    """One expected output as retained so far. `file` is relative to the store.

    `verified` is a decoded file whose bytes match the recorded digest; `gap` is an output never
    retained (or retained undecodable); `missing` and `altered` are retained files whose bytes are
    gone or no longer match. `sha256` is always the recorded digest, never the file's now."""

    node_id: str
    replica: int
    file: str | None
    path: Path | None
    sha256: str | None
    width: int | None
    height: int | None
    status: Literal["verified", "missing", "altered", "gap"]


@dataclass(frozen=True)
class Result:
    """Where an attempt stands. `uncertain` means acceptance or completion cannot be established
    from the record and the server: the graph is never submitted again to find out."""

    state: State
    operation_id: str
    iteration_id: str
    attempt_id: str
    prompt_id: str | None
    graph_sha256: str | None
    base: str
    candidate: str
    controls: Mapping[str, Any]
    inputs: Mapping[str, str]
    seeds: tuple[Mapping[str, int], ...]
    failure: str | None
    slots: tuple[Slot, ...]


def dispatch(
    target: Path,
    source: RunSource,
    approval: Approval | None,
    *,
    store: Path,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
    scope: Collection[str],
    inputs: Mapping[str, str],
    seeds: Sequence[Mapping[str, int]],
    replicas: int,
    outputs: int,
    budget: int,
    edits: Sequence[SetControl] = (),
    platform_policy: Mapping[str, Any] | None = None,
    timeout_s: float = DEFAULT_RUN_TIMEOUT_S,
) -> Result:
    """Submit the approved graph once and wait for it, or `Refusal` with nothing submitted.

    The grant is checked as `materialize` does, then the attempt is claimed exclusively. A claim
    already held means this request was made before (or is running now): its recorded state is
    recovered and nothing is enqueued, unless the request differs from the recorded one, which
    refuses. Wire or server faults after the enqueue are recorded, not raised.
    """
    materialized = materialize(
        target,
        source,
        approval,
        operation_id=operation_id,
        iteration_id=iteration_id,
        attempt_id=attempt_id,
        scope=scope,
        inputs=inputs,
        seeds=seeds,
        replicas=replicas,
        outputs=outputs,
        budget=budget,
        edits=edits,
        platform_policy=platform_policy,
    )
    run = _attempt_directory(store, operation_id, iteration_id, attempt_id)
    _claim_operation(store, operation_id, iteration_id, attempt_id)
    held = _Attempt(
        phase="claimed",
        operation_id=operation_id,
        iteration_id=iteration_id,
        attempt_id=attempt_id,
        request_sha256=_request_digest(materialized),
        base=materialized.approval.base,
        candidate=materialized.approval.candidate,
        controls=_controls(materialized),
        expected=expected_outputs(materialized.graph),
        inputs=dict(materialized.approval.inputs),
        seeds=dict(materialized.approval.seeds[0]),
    )
    run.path.mkdir(parents=True, exist_ok=True)
    try:
        run.write_record(RECORD_FILE, held, exclusive=True)
    except FileExistsError:
        earlier = _read(run, operation_id, iteration_id, attempt_id)
        if earlier.request_sha256 != held.request_sha256:
            raise Refusal(
                "This attempt already holds a different request: new work needs a fresh "
                "operation, iteration, attempt and approval."
            ) from None
        return _resolve(run, earlier, source, store, timeout_s)
    try:
        wired, references = _upload(run, source, materialized)
    except ComfyOptError as error:
        failed = held.model_copy(update={"phase": "failed", "failure": fault_of(error)})
        run.write_record(RECORD_FILE, failed)
        return _result(run, failed, store)
    held = held.model_copy(
        update={
            "phase": "submitting",
            "references": references,
            "graph_sha256": graph_sha256(wired),
        }
    )
    run.write_record(RECORD_FILE, held)  # the intent, durable before the one enqueue
    try:
        prompt_id = source.submit(wired)
    except ComfyOptError as error:
        if error.code != "comfy_rejected":
            return _result(run, held, store)  # no acknowledgement: uncertain, never retried
        held = held.model_copy(
            update={
                "phase": "failed",
                "failure": Failure(phase="submit", code=error.code, message=error.message),
            }
        )
        run.write_record(RECORD_FILE, held)
        return _result(run, held, store)
    held = held.model_copy(update={"phase": "acknowledged", "prompt_id": prompt_id})
    run.write_record(RECORD_FILE, held)  # the prompt ID, durable before the first wait
    return _resolve(run, held, source, store, timeout_s)


def reopen(
    store: Path,
    *,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
    source: RunSource | None = None,
    timeout_s: float = DEFAULT_RUN_TIMEOUT_S,
) -> Result:
    """Where an earlier attempt stands, from the store alone. With `source` a known job is
    queried and its outputs retained; nothing is ever enqueued."""
    run = _attempt_directory(store, operation_id, iteration_id, attempt_id)
    if not (run.path / RECORD_FILE).exists():
        raise Refusal(f"The store holds no attempt {operation_id}/{iteration_id}/{attempt_id}.")
    record = _read(run, operation_id, iteration_id, attempt_id)
    return _resolve(run, record, source, store, timeout_s)


def _attempt_directory(store: Path, operation: str, iteration: str, attempt: str) -> RunDirectory:
    parts = (validate_run_id(part) for part in (operation, iteration, attempt))
    return RunDirectory(store.joinpath(*parts))


class _OperationClaim(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    iteration_id: str
    attempt_id: str


def _claim_operation(store: Path, operation: str, iteration: str, attempt: str) -> None:
    """Hold the operation for this iteration and attempt, or refuse: another iteration or attempt
    under the same operation is the same submission under a new alias."""
    home = RunDirectory(store / validate_run_id(operation))
    home.path.mkdir(parents=True, exist_ok=True)
    mine = _OperationClaim(iteration_id=iteration, attempt_id=attempt)
    try:
        home.write_record(OPERATION_FILE, mine, exclusive=True)
    except FileExistsError:
        text = (home.path / OPERATION_FILE).read_text("utf-8")
        if _OperationClaim.model_validate_json(text) != mine:
            raise Refusal(
                f"Operation {operation} already ran as another iteration or attempt: a new "
                "render needs a fresh operation, iteration, attempt and approval."
            ) from None


def _controls(materialized: Materialized) -> dict[str, Any]:
    return {
        f"{c.node_id}.{c.key}": materialized.graph[c.node_id]["inputs"][c.key]
        for c in materialized.difference.controls
        if c.key in materialized.graph.get(c.node_id, {}).get("inputs", {})
    }


def _read(run: RunDirectory, operation: str, iteration: str, attempt: str) -> _Attempt:
    """The attempt's record, which must be the one for these ids: a record copied from another
    attempt is not this attempt's history, and nothing is queried on its say-so."""
    record = _Attempt.model_validate_json((run.path / RECORD_FILE).read_text("utf-8"))
    if (record.operation_id, record.iteration_id, record.attempt_id) != (
        operation,
        iteration,
        attempt,
    ):
        raise Refusal(
            f"The record held for {operation}/{iteration}/{attempt} belongs to "
            f"{record.operation_id}/{record.iteration_id}/{record.attempt_id}."
        )
    return record


def _request_digest(materialized: Materialized) -> str:
    return graph_sha256(
        {"approval": dataclasses.asdict(materialized.approval), "graph": materialized.graph}
    )


def _upload(
    run: RunDirectory, source: RunSource, materialized: Materialized
) -> tuple[ApiWorkflow, tuple[ReferenceRecord, ...]]:
    """Upload the approved bytes, staged under the attempt so no mutable file is read again."""
    stored: dict[str, str] = {}
    references: list[ReferenceRecord] = []
    for upload in materialized.uploads:
        name = f"comfy-opt-{upload.sha256[:16]}{PurePosixPath(upload.name).suffix}"
        staged = run.path / "inputs" / name
        staged.parent.mkdir(exist_ok=True)
        staged.write_bytes(upload.content)
        stored[upload.node_id] = source.upload_reference(staged, name)
        references.append(
            ReferenceRecord(
                slot=upload.slot,
                node_id=upload.node_id,
                image=upload.name,
                sha256=upload.sha256,
                uploaded_as=stored[upload.node_id],
            )
        )
    return materialized.wired(stored), tuple(references)


def _resolve(
    run: RunDirectory, record: _Attempt, source: RunSource | None, store: Path, timeout_s: float
) -> Result:
    if record.phase == "acknowledged" and source is not None:
        with _recovering(run) as active:
            if active:
                # Read again now the recovery is ours: an earlier one may have settled it.
                current = _read(run, record.operation_id, record.iteration_id, record.attempt_id)
                if current.phase == "acknowledged":
                    current = _recover(run, current, source, timeout_s)
                record = current
    return _result(run, record, store)


@contextlib.contextmanager
def _recovering(run: RunDirectory) -> Iterator[bool]:
    """Be the one observer recovering this attempt, or yield False without waiting. The hold is a
    lock on the open attempt directory: it ends when the block does, however it ends, and with
    the process, so nothing is left to clear. A reader that does not get it reads the record as
    it stands (pending) and may reopen once the recovery has finished."""
    descriptor = os.open(run.path, os.O_RDONLY)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True
    finally:
        os.close(descriptor)


def _recover(
    run: RunDirectory, record: _Attempt, source: RunSource, timeout_s: float
) -> _Attempt:
    """Query the acknowledged job and keep what it produced. A job the server cannot answer for,
    or outputs that cannot be fetched, leave the phase `acknowledged`, to be asked again."""
    assert record.prompt_id is not None
    expected = list(record.expected)
    try:
        outcome = source.await_completion(record.prompt_id, timeout_s=timeout_s)
    except ComfyOptError:
        return record
    outputs = record.outputs or missing_slots(expected)  # earlier retained evidence stands
    failure = outcome_failure(outcome)
    if failure is None:
        outputs, failure, unfinished = collect_outputs(
            source, run, 0, record.prompt_id, expected, record.outputs
        )
        if unfinished:
            partial = record.model_copy(update={"outputs": outputs, "failure": failure})
            run.write_record(RECORD_FILE, partial)
            return partial
    done = record.model_copy(
        update={
            "phase": "failed" if failure else "completed",
            "failure": failure,
            "outputs": outputs,
        }
    )
    run.write_record(RECORD_FILE, done)
    return done


def _result(run: RunDirectory, record: _Attempt, store: Path) -> Result:
    state: State = "uncertain"
    if record.phase == "completed" or record.phase == "failed":
        state = record.phase
    evidence = record.outputs or missing_slots(list(record.expected))
    return Result(
        state=state,
        operation_id=record.operation_id,
        iteration_id=record.iteration_id,
        attempt_id=record.attempt_id,
        prompt_id=record.prompt_id,
        graph_sha256=record.graph_sha256,
        base=record.base,
        candidate=record.candidate,
        controls=record.controls,
        inputs=record.inputs,
        seeds=(record.seeds,),
        failure=None if record.failure is None else record.failure.message,
        slots=tuple(_slot(run, o, store) for o in evidence),
    )


def _slot(run: RunDirectory, output: OutputEvidence, store: Path) -> Slot:
    """The slot as the retained bytes stand now, checked against the recorded digest."""
    status: Literal["verified", "missing", "altered", "gap"] = "gap"
    path: Path | None = None
    file: str | None = None
    if output.file is not None and not output.missing:
        path = (run.path / output.file).resolve()
        if path.is_relative_to(run.path.resolve()):
            file = path.relative_to(store.resolve()).as_posix()
            path = run.path / output.file
            status = _verify(path, output)
        else:  # a record that points outside the attempt is not evidence of a retained file
            path = None
            status = "altered"
    return Slot(
        node_id=output.node_id,
        replica=0,
        file=file,
        path=path,
        sha256=output.sha256,
        width=output.width,
        height=output.height,
        status=status,
    )


def _verify(path: Path, output: OutputEvidence) -> Literal["verified", "missing", "altered", "gap"]:
    try:
        found = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"
    if output.sha256 is None or found != output.sha256:
        return "altered"
    return "verified" if output.decoded else "gap"


ASSESSMENTS_DIR = "assessments"
"""Under an attempt's directory, one directory per assessment identity."""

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
    """One assessment as the store holds it: `manifest` is the evaluator's own record (evaluator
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
    store: Path,
    *,
    assessment_id: str,
    criteria: Goal,
    critic: MediaCritic,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
) -> Assessment:
    """Measure the attempt's retained images with `critic` under `criteria`, or refuse.

    An attempt the store does not hold, or an assessment identity already used under it, refuses
    before the critic is asked anything. Only a slot whose retained bytes still match its recorded
    digest is shown to the critic; every other slot is missing evidence.
    """
    attempt = reopen(
        store, operation_id=operation_id, iteration_id=iteration_id, attempt_id=attempt_id
    )
    home = _attempt_directory(store, operation_id, iteration_id, attempt_id).path
    held = tuple(_held(slot) for slot in attempt.slots)
    run = RunDirectory.claim(home / ASSESSMENTS_DIR / validate_run_id(assessment_id))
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
    outputs = tuple(
        OutputEvidence(
            node_id=slot.node_id,
            output_index=0,
            file=_keep(run, number, slot, data),
            sha256=slot.sha256,
            decoded=True,
            width=slot.width,
            height=slot.height,
        )
        if data is not None
        else OutputEvidence(node_id=slot.node_id, output_index=0, missing=True)
        for number, (slot, data) in enumerate(zip(attempt.slots, held, strict=True))
    )
    evidence = RunEvidence(
        run_id=assessment_id,
        run_dir=str(run.path),
        graph_sha256=attempt.graph_sha256,
        prompt_id=attempt.prompt_id,
        replicas=(ReplicaEvidence(index=0, seeds=dict(attempt.seeds[0]), outputs=outputs),),
        references=(),
        failure=None if attempt.failure is None else Failure(message=attempt.failure),
        logs=None,
    )
    evaluate_goal(criteria, evidence, critic)
    return _read_assessment(run.path, store, (operation_id, iteration_id, attempt_id))


def _held(slot: Slot) -> bytes | None:
    """The slot's bytes, read once now, when they still match the recorded digest."""
    if slot.status != "verified" or slot.path is None:
        return None
    try:
        data = slot.path.read_bytes()
    except OSError:
        return None
    return data if hashlib.sha256(data).hexdigest() == slot.sha256 else None


def _keep(run: RunDirectory, number: int, slot: Slot, data: bytes) -> str:
    """Keep the verified bytes in the assessment's own directory, so the analyst is shown exactly
    them and the record can be checked against them later; the name relative to that directory."""
    name = f"{IMAGES_DIR}/{number}{slot.path.suffix if slot.path else ''}"
    (run.path / IMAGES_DIR).mkdir(exist_ok=True)
    (run.path / name).write_bytes(data)
    return name


def assessments(
    store: Path, *, operation_id: str, iteration_id: str, attempt_id: str
) -> tuple[Assessment, ...]:
    """Every finished assessment of the attempt, from the store alone."""
    home = _attempt_directory(store, operation_id, iteration_id, attempt_id).path
    if not (home / RECORD_FILE).exists():
        raise Refusal(f"The store holds no attempt {operation_id}/{iteration_id}/{attempt_id}.")
    return tuple(
        _read_assessment(directory, store, (operation_id, iteration_id, attempt_id))
        for directory in sorted((home / ASSESSMENTS_DIR).glob("*"))
        if (directory / MANIFEST_FILE).is_file()
    )


def _read_assessment(directory: Path, store: Path, attempt: tuple[str, str, str]) -> Assessment:
    """One assessment, refused unless its records name this directory and this attempt and every
    image it kept still matches its recorded digest, so a copied or edited record is not read as
    another observation."""
    held = _Assessed.model_validate_json((directory / ASSESSMENT_FILE).read_text("utf-8"))
    manifest = ResultsManifest.model_validate_json((directory / MANIFEST_FILE).read_text("utf-8"))
    named = (held.operation_id, held.iteration_id, held.attempt_id)
    if (
        held.assessment_id != directory.name
        or manifest.run_id != directory.name
        or named != attempt
    ):
        raise Refusal(
            f"The assessment in {directory.name} records {held.assessment_id!r} of "
            f"{'/'.join(named)}, not this attempt's {directory.name!r}."
        )
    for replica in manifest.replicas:
        for output in replica.outputs:
            if output.file is not None and not _kept(directory, output.file, output.sha256):
                raise Refusal(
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
        result=map_evaluation(manifest, directory.relative_to(store).as_posix()),
    )


def _kept(directory: Path, file: str, sha256: str | None) -> bool:
    path = (directory / file).resolve()
    if sha256 is None or not path.is_relative_to(directory.resolve()):
        return False
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == sha256
    except OSError:
        return False
