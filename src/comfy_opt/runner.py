"""The plugin runner (ADR-0017): assemble, upload references, submit, wait, collect, record.

Emits raw evidence and interprets nothing. It never imports optimus; the adapter wraps its
`RunEvidence` as optimus's `RunnerOutput`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from comfy_opt.comfy_client import ComfyUnreachableError, OutputRef, RunOutcome
from comfy_opt.core.assembler import (
    assemble_target,
    expected_outputs,
    graph_sha256,
    seed_inputs,
    wire_references,
)
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.log_window import log_window
from comfy_opt.core.media import probe_image
from comfy_opt.core.platform_schemas import DEFAULT_RUN_TIMEOUT_S
from comfy_opt.core.references import ReferencePlan, plan_references
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import (
    Failure,
    OutputEvidence,
    Phase,
    ReferenceRecord,
    ReplicaEvidence,
    RunEvidence,
)
from comfy_opt.core.workflow_format import ApiWorkflow

LOG_TAIL_LINES = 2000

_LOG = logging.getLogger(__name__)


class RunSource(Protocol):
    """What the runner asks of the ComfyUI facade."""

    def check_reachable(self) -> None: ...

    def upload_reference(self, source: Path, name: str) -> str: ...

    def submit(self, graph: Mapping[str, Any]) -> str: ...

    def await_completion(self, prompt_id: str, *, timeout_s: float = ...) -> RunOutcome: ...

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]: ...

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path: ...

    def logs(self, max_lines: int = ...) -> str | None: ...


def run_evaluation(
    target: Path,
    source: RunSource,
    run: RunDirectory,
    *,
    timeout_s: float = DEFAULT_RUN_TIMEOUT_S,
    trusted_dir: Path | None = None,
    raise_when_unreachable: bool = True,
) -> RunEvidence:
    """Run `target`'s current state once on ComfyUI and return what happened.

    Order: assemble and plan references from the files (a local fault raises and marks the run
    failed), probe reachability (an unreachable ComfyUI raises `comfy_unreachable` before
    anything is submitted, status `failed`), upload references and wire them, hash and submit,
    wait, read the history, fetch and probe each expected output, then capture the log tail.
    From the probe on, a ComfyUI-side fault is returned as evidence with its phase and status
    `failed`; the status stays `running` on a clean run until the evaluator completes it.

    The sidecar is read from `trusted_dir` when given (a worktree has none). With
    `raise_when_unreachable` false, an unreachable probe is returned as evidence with phase
    `unreachable` instead of raised; the status is marked failed either way. The log capture is
    the window between a tail read just before submission and one after the run.
    """
    started = time.monotonic()
    _LOG.info("run %s started", run.run_id)
    try:
        graph, plans = _prepare(target, trusted_dir)
    except ComfyOptError as error:
        run.write_status("failed", Failure(code=error.code, message=error.message))
        _LOG.warning("run %s failed locally (%s), %.1fs", run.run_id, error.code, _since(started))
        raise
    try:
        source.check_reachable()
    except ComfyOptError as error:
        run.write_status("failed", _fault(error))
        _LOG.warning("run %s failed to start (%s), %.1fs", run.run_id, error.code, _since(started))
        if raise_when_unreachable:
            raise
        return _evidence(
            run, graph, digest=None, prompt_id=None, references=[],
            outputs=_missing_slots(list(expected_outputs(graph))),
            failure=_fault(error), logs=None,
        )  # fmt: skip
    evidence = _execute(source, run, graph, plans, timeout_s)
    if evidence.failure is not None:
        run.write_status("failed", evidence.failure)
        phase = evidence.failure.phase
        _LOG.warning("run %s failed in phase %s, %.1fs", run.run_id, phase, _since(started))
    else:
        _LOG.info("run %s collected after %.1fs", run.run_id, _since(started))
    return evidence


def _since(started: float) -> float:
    return time.monotonic() - started


def _prepare(
    target: Path, trusted_dir: Path | None
) -> tuple[ApiWorkflow, tuple[ReferencePlan, ...]]:
    """Assemble the graph and plan reference uploads; every fault here is local."""
    return assemble_target(target, trusted_dir), plan_references(target, trusted_dir)


def _fault(error: ComfyOptError) -> Failure:
    phase: Phase = "unreachable" if isinstance(error, ComfyUnreachableError) else "mcp"
    return Failure(phase=phase, code=error.code, message=error.message)


def _missing_slots(nodes: list[str]) -> tuple[OutputEvidence, ...]:
    return tuple(OutputEvidence(node_id=n, output_index=0, missing=True) for n in nodes)


def _evidence(
    run: RunDirectory,
    graph: ApiWorkflow,
    *,
    digest: str | None,
    prompt_id: str | None,
    references: list[ReferenceRecord],
    outputs: tuple[OutputEvidence, ...],
    failure: Failure | None,
    logs: str | None,
) -> RunEvidence:
    return RunEvidence(
        run_id=run.run_id,
        run_dir=str(run.path),
        graph_sha256=digest,
        prompt_id=prompt_id,
        replicas=(ReplicaEvidence(index=0, seeds=seed_inputs(graph), outputs=outputs),),
        references=tuple(references),
        failure=failure,
        logs=logs,
    )


def _execute(
    source: RunSource,
    run: RunDirectory,
    graph: ApiWorkflow,
    plans: tuple[ReferencePlan, ...],
    timeout_s: float,
) -> RunEvidence:
    expected = list(expected_outputs(graph))
    nothing = _missing_slots(expected)
    references: list[ReferenceRecord] = []
    uploaded: dict[str, str] = {}
    try:
        for plan in plans:
            name = f"comfy-opt-{plan.sha256[:16]}{plan.path.suffix}"
            stored = source.upload_reference(plan.path, name)
            uploaded[plan.node_id] = stored
            references.append(
                ReferenceRecord(
                    slot=plan.slot,
                    node_id=plan.node_id,
                    image=plan.image,
                    sha256=plan.sha256,
                    uploaded_as=stored,
                )
            )
    except ComfyOptError as error:
        return _evidence(
            run, graph, digest=None, prompt_id=None, references=references,
            outputs=nothing, failure=_fault(error), logs=None,
        )  # fmt: skip
    graph = wire_references(graph, uploaded)
    digest = graph_sha256(graph)
    before = _read_tail(source)
    try:
        prompt_id = source.submit(graph)
    except ComfyOptError as error:
        rejected = error.code == "comfy_rejected"
        refusal = (
            Failure(phase="submit", code=error.code, message=error.message)
            if rejected
            else _fault(error)
        )
        return _evidence(
            run, graph, digest=digest, prompt_id=None, references=references,
            outputs=nothing, failure=refusal, logs=None,
        )  # fmt: skip

    outputs = nothing
    failure: Failure | None
    try:
        outcome = source.await_completion(prompt_id, timeout_s=timeout_s)
    except ComfyOptError as error:
        failure = _fault(error)
    else:
        failure = _outcome_failure(outcome)
        if failure is None:
            outputs, failure = _collect(source, run, prompt_id, expected)
    logs = None
    if failure is None or failure.phase != "unreachable":
        logs = _capture_logs(source, run, before)
    return _evidence(
        run, graph, digest=digest, prompt_id=prompt_id, references=references,
        outputs=outputs, failure=failure, logs=logs,
    )  # fmt: skip


def _outcome_failure(outcome: RunOutcome) -> Failure | None:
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


def _collect(
    source: RunSource, run: RunDirectory, prompt_id: str, expected: list[str]
) -> tuple[tuple[OutputEvidence, ...], Failure | None]:
    try:
        refs = source.run_outputs(prompt_id)
    except ComfyOptError as error:
        return _missing_slots(expected), _fault(error)
    outputs: list[OutputEvidence] = []
    for node_id in expected:
        node_refs = [ref for ref in refs if ref.node_id == node_id]
        if not node_refs:
            outputs.append(OutputEvidence(node_id=node_id, output_index=0, missing=True))
        for index, ref in enumerate(node_refs):
            try:
                outputs.append(_retain(source, run, ref, index))
            except ComfyUnreachableError as error:
                reached = {o.node_id for o in outputs}
                pending = [n for n in expected if n not in reached]
                outputs.extend(_missing_slots(pending))
                return tuple(outputs), _fault(error)
            except ComfyOptError as error:
                outputs.append(
                    OutputEvidence(
                        node_id=node_id, output_index=index, missing=True, error=error.message
                    )
                )
    retained = [o for o in outputs if not o.missing]
    if not retained:
        message = "the run succeeded but no expected output could be retrieved"
        return tuple(outputs), Failure(phase="mcp", message=message)
    if not any(o.decoded for o in retained):
        message = f"no output decoded: {retained[0].error or 'unreadable image'}"
        return tuple(outputs), Failure(phase="decode", message=message)
    return tuple(outputs), None


def _retain(source: RunSource, run: RunDirectory, ref: OutputRef, index: int) -> OutputEvidence:
    saved = source.fetch_output(ref, run.output_dir(0, ref.node_id, index))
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
