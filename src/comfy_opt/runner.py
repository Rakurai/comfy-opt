"""The plugin runner (ADR-0017): assemble, upload references, submit, wait, collect, record.

Emits raw evidence and interprets nothing. It never imports optimus; the adapter wraps its
`RunEvidence` as optimus's `RunnerOutput`.
"""

from __future__ import annotations

import copy
import logging
import tempfile
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from comfy_opt.comfy_client import ComfyUnreachableError, OutputRef, RunOutcome
from comfy_opt.core.assembler import (
    assemble_with_pins,
    expected_outputs,
    graph_sha256,
    wire_references,
)
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.log_window import log_window
from comfy_opt.core.media import probe_image
from comfy_opt.core.platform_schemas import DEFAULT_RUN_TIMEOUT_S
from comfy_opt.core.references import ReferencePlan, plan_references
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import (
    ExecutionJournal,
    Failure,
    OutputEvidence,
    Phase,
    Receipt,
    ReceiptState,
    ReferenceRecord,
    ReplicaEvidence,
    RunEvidence,
    SeedStrategy,
)
from comfy_opt.core.seeds import SeedPlan, plan_seeds
from comfy_opt.core.template import read_template
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.workflow_inputs import read_declarations

LOG_TAIL_LINES = 2000

_LOG = logging.getLogger(__name__)


class RunSource(Protocol):
    """What the runner asks of the ComfyUI facade."""

    def check_reachable(self) -> None: ...

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog: ...

    def upload_reference(self, source: Path, name: str) -> str: ...

    def submit(self, graph: Mapping[str, Any]) -> str: ...

    def await_completion(self, prompt_id: str, *, timeout_s: float = ...) -> RunOutcome: ...

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]: ...

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path: ...

    def logs(self, max_lines: int = ...) -> str | None: ...


@dataclass(frozen=True)
class ReplicaSettings:
    """What a run needs to render its seed replicas: how many, the chain seed (already resolved
    from the override or the target's first commit) and the run identity the draws depend on."""

    count: int
    chain_seed: int
    run_identity: str


JOURNAL_FILE = "execution.json"
"""The execution's receipts and evidence, in its run directory."""


@dataclass(frozen=True)
class Staged:
    """What one execution submits, read once: the exact graph, the template its seeds resolve
    against, the node catalog when it was read, the goal's pins and each reference image with the
    bytes that were judged. Nothing here is read from the files again."""

    graph: ApiWorkflow
    template: ApiWorkflow
    catalog: NodeCatalog | None
    pins: tuple[PinnedInput, ...]
    references: tuple[ReferencePlan, ...]


Authorize = Callable[[SeedPlan], str | None]
"""The caller's last check before anything is uploaded: the seed plan this execution would use,
answered with the reason to refuse it, or `None`."""

REFUSED = "approval_refused"
"""The failure code of an execution the caller's check refused: nothing was uploaded or sent."""


@dataclass(frozen=True)
class Executed:
    """What `run_staged` found: the evidence and the receipt of each replica it began."""

    evidence: RunEvidence
    receipts: tuple[Receipt, ...]


def run_evaluation(
    target: Path,
    source: RunSource,
    run: RunDirectory,
    settings: ReplicaSettings,
    *,
    timeout_s: float = DEFAULT_RUN_TIMEOUT_S,
) -> RunEvidence:
    """Run `target`'s current state as seed replicas, one after another, and return what happened.

    The files are read once into a `Staged` execution (a local fault raises and marks the run
    failed) and executed by `run_staged`.
    """
    try:
        graph, template, pins, plans = _prepare(target)
    except ComfyOptError as error:
        run.write_status("failed", Failure(code=error.code, message=error.message))
        _LOG.warning("run %s failed locally (%s)", run.run_id, error.code)
        raise
    return run_staged(
        Staged(graph, template, None, pins, plans), source, run, settings, timeout_s=timeout_s,
        read_catalog=True,
    ).evidence  # fmt: skip


def run_staged(
    staged: Staged,
    source: RunSource,
    run: RunDirectory,
    settings: ReplicaSettings,
    *,
    timeout_s: float = DEFAULT_RUN_TIMEOUT_S,
    read_catalog: bool = False,
    authorize: Authorize | None = None,
) -> Executed:
    """Execute `staged` as seed replicas, one after another, and return what happened.

    Order: probe reachability once (an unreachable ComfyUI raises `comfy_unreachable` before
    anything is submitted, status `failed`), read the node catalog when `read_catalog` (any fault
    falls back to seed names), plan the seeds, let `authorize` refuse the plan (a `failed` run of
    code `approval_refused` with nothing uploaded or submitted), upload references once from the
    staged bytes and wire them, then per replica write its seeds into a copy of the graph, hash,
    journal the intent, submit, journal the receipt, wait, read the history, fetch and probe each
    expected output. A replica-level fault (runtime error, decode failure, missing output) stays
    on its replica and the next one runs; a run-level fault (rejection, unreachability, a wait
    that runs out, an upload failure, an unreadable answer) stops the run and is its failure. When
    no replica decoded, the run's failure is the first replica's. The status stays `running` on a
    clean run until the evaluator completes it. The journal holds the evidence before the function
    returns.

    The log capture is the window between a tail read just before the first submission and one
    after the last run.
    """
    started = time.monotonic()
    _LOG.info("run %s started", run.run_id)
    try:
        source.check_reachable()
    except ComfyOptError as error:
        run.write_status("failed", fault_of(error))
        _LOG.warning("run %s failed to start (%s), %.1fs", run.run_id, error.code, _since(started))
        raise
    catalog = _read_catalog(source, staged.template) if read_catalog else staged.catalog
    plan = plan_seeds(
        staged.graph,
        staged.template,
        catalog,
        staged.pins,
        settings.chain_seed,
        settings.run_identity,
        settings.count,
    )
    journal = _Journal(run, plan.replica_count, tuple(expected_outputs(staged.graph)))
    reason = None if authorize is None else authorize(plan)
    if reason is not None:
        refusal = Failure(code=REFUSED, message=reason)
        evidence = _evidence(
            run, references=[], failure=refusal, logs=None,
            replicas=[_unrun_replica(0, staged.graph, plan.replicas[0])], plan=plan,
        )  # fmt: skip
        journal.finish(evidence)
        run.write_status("failed", refusal)
        _LOG.warning("run %s refused before submission", run.run_id)
        return Executed(evidence, journal.receipts)
    evidence = _execute(source, run, journal, staged.graph, staged.references, plan, timeout_s)
    journal.finish(evidence)
    if evidence.failure is not None:
        run.write_status("failed", evidence.failure)
        phase = evidence.failure.phase
        _LOG.warning("run %s failed in phase %s, %.1fs", run.run_id, phase, _since(started))
    else:
        _LOG.info("run %s collected after %.1fs", run.run_id, _since(started))
    return Executed(evidence, journal.receipts)


class _Journal:
    """The execution's receipts, rewritten whole and atomically at each step."""

    def __init__(self, run: RunDirectory, replicas: int, expected: tuple[str, ...]) -> None:
        self._run = run
        self._replicas = replicas
        self._expected = expected
        self._receipts: list[Receipt] = []

    @property
    def receipts(self) -> tuple[Receipt, ...]:
        return tuple(self._receipts)

    def intend(self, replica: int, digest: str) -> None:
        """Durable before the replica's one enqueue: a process that ends there left `intent`."""
        self._receipts.append(Receipt(replica=replica, graph_sha256=digest, state="intent"))
        self._write(None)

    def settle(self, replica: int, state: ReceiptState, prompt_id: str | None = None) -> None:
        self._receipts = [
            r.model_copy(update={"state": state, "prompt_id": prompt_id})
            if r.replica == replica
            else r
            for r in self._receipts
        ]
        self._write(None)

    def complete(self, replica: int) -> None:
        """The server answered for the job: it ended, whatever came of it."""
        self._receipts = [
            r.model_copy(update={"completed": True}) if r.replica == replica else r
            for r in self._receipts
        ]
        self._write(None)

    def finish(self, evidence: RunEvidence) -> None:
        self._write(evidence)

    def _write(self, evidence: RunEvidence | None) -> None:
        self._run.write_record(
            JOURNAL_FILE,
            ExecutionJournal(
                run_id=self._run.run_id,
                execution=self._run.execution,
                replicas=self._replicas,
                expected=self._expected,
                receipts=tuple(self._receipts),
                evidence=evidence,
            ),
        )


def _since(started: float) -> float:
    return time.monotonic() - started


def _prepare(
    target: Path,
) -> tuple[ApiWorkflow, ApiWorkflow, tuple[PinnedInput, ...], tuple[ReferencePlan, ...]]:
    """Assemble the graph, read the template and pins, plan reference uploads; every fault here
    is local."""
    pins = read_declarations(target).pins
    graph = assemble_with_pins(target, pins)
    return graph, read_template(target), pins, plan_references(target)


def _read_catalog(source: RunSource, template: ApiWorkflow) -> NodeCatalog | None:
    """The catalog for the template's class types, or none when it cannot be read."""
    class_types = {node.get("class_type", "") for node in template.values()}
    try:
        return source.node_catalog(class_types)
    except ComfyOptError as error:
        _LOG.warning("node catalog unreadable (%s); detecting seeds by name", error.code)
        return None


def fault_of(error: ComfyOptError) -> Failure:
    phase: Phase = "unreachable" if isinstance(error, ComfyUnreachableError) else "mcp"
    return Failure(phase=phase, code=error.code, message=error.message)


def missing_slots(nodes: list[str]) -> tuple[OutputEvidence, ...]:
    return tuple(OutputEvidence(node_id=n, output_index=0, missing=True) for n in nodes)


def _unrun_replica(
    index: int,
    graph: ApiWorkflow,
    seeds: Mapping[str, int],
    *,
    digest: str | None = None,
) -> ReplicaEvidence:
    """A replica that produced nothing: every expected slot missing."""
    return ReplicaEvidence(
        index=index,
        seeds=dict(seeds),
        outputs=missing_slots(list(expected_outputs(graph))),
        graph_sha256=digest,
    )


def _evidence(
    run: RunDirectory,
    *,
    references: list[ReferenceRecord],
    failure: Failure | None,
    logs: str | None,
    replicas: list[ReplicaEvidence],
    prompt_id: str | None = None,
    plan: SeedPlan | None = None,
) -> RunEvidence:
    first = replicas[0]
    return RunEvidence(
        run_id=run.run_id,
        run_dir=str(run.path),
        graph_sha256=first.graph_sha256,
        prompt_id=prompt_id,
        replicas=tuple(replicas),
        references=tuple(references),
        failure=failure,
        logs=logs,
        seed_strategy=None if plan is None else SeedStrategy(**plan.strategy.as_mapping()),
        seed_detection=None if plan is None else plan.detection,
        execution=run.execution,
    )


def _execute(
    source: RunSource,
    run: RunDirectory,
    journal: _Journal,
    graph: ApiWorkflow,
    plans: tuple[ReferencePlan, ...],
    plan: SeedPlan,
    timeout_s: float,
) -> RunEvidence:
    expected = list(expected_outputs(graph))
    references: list[ReferenceRecord] = []
    uploaded: dict[str, str] = {}
    try:
        with tempfile.TemporaryDirectory(prefix="comfy-opt-upload-") as staging:
            for ref_plan in plans:
                name = f"comfy-opt-{ref_plan.sha256[:16]}{ref_plan.path.suffix}"
                staged_file = Path(staging) / name
                staged_file.write_bytes(ref_plan.content)  # the judged bytes, not the file again
                stored = source.upload_reference(staged_file, name)
                uploaded[ref_plan.node_id] = stored
                references.append(
                    ReferenceRecord(
                        slot=ref_plan.slot,
                        node_id=ref_plan.node_id,
                        image=ref_plan.image,
                        sha256=ref_plan.sha256,
                        uploaded_as=stored,
                    )
                )
    except ComfyOptError as error:
        return _evidence(
            run, references=references, failure=fault_of(error), logs=None,
            replicas=[_unrun_replica(0, graph, plan.replicas[0])], plan=plan,
        )  # fmt: skip
    wired = wire_references(graph, uploaded)
    before = _read_tail(source)
    replicas: list[ReplicaEvidence] = []
    first_prompt: str | None = None
    submitted = False
    fatal: Failure | None = None
    for index, seeds in enumerate(plan.replicas):
        replica_graph = _with_seeds(wired, seeds, plan.identities)
        digest = graph_sha256(replica_graph)
        journal.intend(index, digest)
        try:
            prompt_id = source.submit(replica_graph)
        except ComfyOptError as error:
            rejected = error.code == "comfy_rejected"
            journal.settle(index, "rejected" if rejected else "unknown")
            fatal = (
                Failure(phase="submit", code=error.code, message=error.message)
                if rejected
                else fault_of(error)
            )
            replicas.append(_unrun_replica(index, graph, seeds, digest=digest))
            break
        journal.settle(index, "accepted", prompt_id)
        submitted = True
        first_prompt = first_prompt or prompt_id
        outputs = missing_slots(expected)
        failure: Failure | None
        try:
            outcome = source.await_completion(prompt_id, timeout_s=timeout_s)
        except ComfyOptError as error:
            failure, fatal_here = fault_of(error), True
        else:
            journal.complete(index)
            failure, fatal_here = outcome_failure(outcome), False
            if failure is None:
                outputs, failure, fatal_here = collect_outputs(
                    source, run, index, prompt_id, expected
                )
        if fatal_here:
            fatal = failure
            failure = None
        replicas.append(
            ReplicaEvidence(
                index=index, seeds=dict(seeds), outputs=outputs, graph_sha256=digest,
                failure=failure, prompt_id=prompt_id,
            )
        )  # fmt: skip
        if fatal is not None:
            break
    if fatal is None and not any(o.decoded for r in replicas for o in r.outputs):
        fatal = replicas[0].failure
    logs = None
    if submitted and (fatal is None or fatal.phase != "unreachable"):
        logs = _capture_logs(source, run, before)
    return _evidence(
        run, references=references, failure=fatal, logs=logs, replicas=replicas,
        prompt_id=first_prompt, plan=plan,
    )  # fmt: skip


def _with_seeds(
    graph: ApiWorkflow, seeds: Mapping[str, int], identities: Mapping[str, tuple[str, str]]
) -> ApiWorkflow:
    """A copy of `graph` with each seed location in `seeds` set to its value at the exact node and
    input `identities` names, so a dot inside either name cannot move a seed to another place."""
    seeded: ApiWorkflow = copy.deepcopy(graph)
    for name, value in seeds.items():
        node_id, key = identities[name]
        seeded[node_id]["inputs"][key] = value
    return seeded


def outcome_failure(outcome: RunOutcome) -> Failure | None:
    error = outcome.error
    if error is not None:
        return Failure(
            phase="runtime",
            code=error.exception_type,
            message=f"{error.node_type} (node {error.node_id}) failed: {error.message}",
            node_id=error.node_id,
        )
    if outcome.status != "success":
        return Failure(phase="runtime", message=f"the run ended with status {outcome.status!r}")
    return None


def _read_tail(source: RunSource) -> str | None:
    try:
        return source.logs(LOG_TAIL_LINES)
    except ComfyOptError:
        return None


def _capture_logs(source: RunSource, run: RunDirectory, before: str | None) -> str | None:
    logs = log_window(before, _read_tail(source))
    if logs is not None:
        run.write_logs(logs)
    return logs


def collect_outputs(
    source: RunSource,
    run: RunDirectory,
    replica: int,
    prompt_id: str,
    expected: list[str],
    retained: Sequence[OutputEvidence] = (),
) -> tuple[tuple[OutputEvidence, ...], Failure | None, bool]:
    """The replica's outputs, its failure, and whether that failure is run-level.

    `retained` is evidence an earlier collection of the same replica recorded, keyed by
    (node, output index). A slot holding a retained file is kept as recorded and never fetched
    again; a recorded gap stays until its output is fetched. A listing that lacks a retained
    slot, or a record that repeats one, contradicts what is known: every known slot stands and
    the collection is unfinished rather than complete."""
    known: dict[tuple[str, int], OutputEvidence] = {}
    for earlier in retained:
        key = (earlier.node_id, earlier.output_index)
        if key in known:
            message = f"the recorded outputs repeat slot {key[0]}-{key[1]}"
            return tuple(retained), Failure(phase="mcp", message=message), True
        known[key] = earlier
    try:
        refs = source.run_outputs(prompt_id)
    except ComfyOptError as error:
        return _in_order(known, expected), fault_of(error), True
    listed = [
        (node_id, index, ref)
        for node_id in expected
        for index, ref in enumerate(r for r in refs if r.node_id == node_id)
    ]
    slots = dict(known)
    for node_id, index, ref in listed:
        current = slots.get((node_id, index))
        if current is not None and current.file is not None and not current.missing:
            continue
        try:
            slots[(node_id, index)] = _retain(source, run, replica, ref, index)
        except ComfyUnreachableError as error:
            for later_node, later_index, _ in listed:  # unreached outputs are explicit gaps
                slots.setdefault(
                    (later_node, later_index),
                    OutputEvidence(node_id=later_node, output_index=later_index, missing=True),
                )
            return _in_order(slots, expected), fault_of(error), True
        except ComfyOptError as error:
            slots[(node_id, index)] = OutputEvidence(
                node_id=node_id, output_index=index, missing=True, error=error.message
            )
    outputs = _in_order(slots, expected)
    kept = {(n, i) for n, i, _ in listed}
    lost = [k for k, o in known.items() if o.file is not None and not o.missing and k not in kept]
    if lost:
        message = f"the server no longer lists retained output {lost[0][0]}-{lost[0][1]}"
        return outputs, Failure(phase="mcp", message=message), True
    retained_now = [o for o in outputs if not o.missing]
    if not retained_now:
        message = "the run succeeded but no expected output could be retrieved"
        return outputs, Failure(phase="mcp", message=message), False
    if not any(o.decoded for o in retained_now):
        message = f"no output decoded: {retained_now[0].error or 'unreadable image'}"
        return outputs, Failure(phase="decode", message=message), False
    return outputs, None, False


def _in_order(
    slots: Mapping[tuple[str, int], OutputEvidence], expected: list[str]
) -> tuple[OutputEvidence, ...]:
    """Each expected node's slots by output index, or one missing slot where it has none."""
    outputs: list[OutputEvidence] = []
    for node_id in expected:
        own = [o for (n, _), o in sorted(slots.items()) if n == node_id]
        outputs.extend(own or missing_slots([node_id]))
    return tuple(outputs)


def _retain(
    source: RunSource, run: RunDirectory, replica: int, ref: OutputRef, index: int
) -> OutputEvidence:
    saved = source.fetch_output(ref, run.output_dir(replica, ref.node_id, index))
    probe = probe_image(saved)
    return OutputEvidence(
        node_id=ref.node_id,
        output_index=index,
        file=saved.relative_to(run.path).as_posix(),
        sha256=probe.sha256,
        decoded=probe.decoded,
        width=probe.width,
        height=probe.height,
        error=probe.error,
    )
