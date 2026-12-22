"""The plugin's `execute` hook: render sample 1 of the workflow once and retain its evidence.

The evidence directory is claimed first, so an attempt that fails early still leaves its status
record. The workflow is submitted as written, apart from project image loaders, which read the
stored copy of their image for this submission only. The hook decides nothing about retries or
repairs: a fault it can classify becomes a failure fact, any other fault is recorded as a
`failed` status and propagates. Pure of the plugin class: it takes the facade opener as an
argument.
"""

from __future__ import annotations

import logging
import tempfile
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from clo.models.plugin import (
    ExecutionRequest,
    ExecutionResult,
    FailureFact,
    FailureKind,
    OutputRecord,
    Responsibility,
    SampleRecord,
    Subject,
)

from comfy_opt.catalog_check import CatalogSource
from comfy_opt.comfy_client import ComfyUnreachableError, OutputRef, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.media import probe_image
from comfy_opt.core.project_images import ImageUpload, plan_uploads
from comfy_opt.core.workflow_file import WORKFLOW_FILE, expected_outputs, read_workflow, wire_images
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.plugin import evidence
from comfy_opt.plugin.evidence import Slot, StatusRecord, Upload

_LOG = logging.getLogger(__name__)


class RunFacade(Protocol):
    """What `execute` asks of the ComfyUI facade."""

    def upload_reference(self, source: Path, name: str) -> str: ...

    def submit(self, graph: Mapping[str, Any]) -> str: ...

    def await_completion(self, prompt_id: str, *, timeout_s: float = ...) -> RunOutcome: ...

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]: ...

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path: ...


class ComfyFacade(CatalogSource, RunFacade, Protocol):
    """The facade the hooks open: the catalog `check` reads and the run `execute` drives."""


Connect = Callable[[str], AbstractContextManager[ComfyFacade]]

_UI_FORMAT = (
    f"{WORKFLOW_FILE} is a UI-format export, not an API-format graph, so nothing was rendered. "
    "Replace it with an API-format graph, or have the operator convert the export with "
    "`comfy-opt import`."
)


@dataclass
class _Attempt:
    """What one attempt has established so far; `finish` writes it as the status record."""

    request: ExecutionRequest
    sample_index: int
    uploads: list[Upload] = field(default_factory=list)
    slots: dict[str, Slot] = field(default_factory=dict)
    outputs: list[OutputRecord] = field(default_factory=list)
    failures: list[FailureFact] = field(default_factory=list)

    @property
    def sample_id(self) -> str:
        return f"sample-{self.sample_index}"

    def subject(self, output_id: str | None = None) -> Subject:
        return Subject(
            execution_id=self.request.execution_id,
            sample_id=self.sample_id,
            output_id=output_id,
        )

    def fail(
        self,
        kind: FailureKind,
        responsibility: Responsibility,
        message: str,
        output_id: str | None = None,
    ) -> None:
        self.failures.append(
            FailureFact(
                responsibility=responsibility,
                kind=kind,
                message=message,
                subject=self.subject(output_id),
            )
        )

    def record(self, state: evidence.State) -> None:
        evidence.write_status(
            self.request.evidence_dir,
            StatusRecord(
                state=state, uploads=tuple(self.uploads), slots=tuple(self.slots.values())
            ),
        )

    def finish(self) -> ExecutionResult:
        ended = any(fact.kind != "partial_output" for fact in self.failures)
        self.record("failed" if ended else "complete")
        return ExecutionResult(
            samples=[SampleRecord(sample_id=self.sample_id, index=self.sample_index)],
            outputs=self.outputs,
            failures=self.failures,
        )


def execute_sample(
    request: ExecutionRequest, connect: Connect, default_url: str, url_name: str
) -> ExecutionResult:
    """Render the first sample of `request` once and return what it left in the evidence
    directory."""
    started = time.monotonic()
    evidence.claim(request.evidence_dir)
    attempt = _Attempt(request, request.first_sample_index)
    try:
        graph = read_workflow(request.project_dir)
        plans = plan_uploads(request.project_dir, graph)
    except ComfyOptError as error:
        attempt.fail("invalid_candidate", "candidate", _unreadable(error))
        return attempt.finish()
    for node_id in expected_outputs(graph):
        slot_id = evidence.output_id(attempt.sample_index, node_id, 0)
        attempt.slots[slot_id] = Slot(
            output_id=slot_id, node_id=node_id, output_index=0, status="missing"
        )
    url = request.environment.get(url_name) or default_url
    try:
        with connect(url) as facade:
            _render(attempt, facade, graph, plans, started)
    except ComfyUnreachableError as error:
        attempt.fail("service_unavailable", "infrastructure", f"ComfyUI is unreachable: {error}")
    except ComfyOptError as error:
        if error.code != "comfy_rejected":
            _abandon(attempt)
            raise
        attempt.fail("invalid_candidate", "candidate", _rejection(error))
    except BaseException:
        _abandon(attempt)
        raise
    return attempt.finish()


def _abandon(attempt: _Attempt) -> None:
    """Leave `failed` as the record of an attempt that ends in a fault the hook does not own."""
    try:
        attempt.record("failed")
    except OSError:
        _LOG.warning("status of %s not recorded as failed", attempt.request.evidence_dir)


def _unreadable(error: ComfyOptError) -> str:
    if error.code == "ui_format_workflow":
        return _UI_FORMAT
    return f"The workflow cannot be read: {error.message}. Correct it before resubmitting."


def _rejection(error: ComfyOptError) -> str:
    nodes = error.details.get("node_errors")
    named = ""
    if isinstance(nodes, dict) and nodes:
        named = f" Nodes named: {', '.join(sorted(map(str, nodes)))}."
    rejected = error.details.get("rejected_outputs")
    outputs = f" Rejected outputs: {rejected}." if rejected else ""
    return f"ComfyUI rejected the submitted graph: {error.message}.{named}{outputs}"


def _upload_all(
    attempt: _Attempt, facade: RunFacade, plans: tuple[ImageUpload, ...]
) -> dict[str, str]:
    """Send each distinct project image once; the stored name by node id."""
    stored_as: dict[str, str] = {}
    by_node: dict[str, str] = {}
    for plan in plans:
        if plan.sha256 not in stored_as:
            name = f"comfy-opt-{plan.sha256[:16]}{plan.path.suffix}"
            stored_as[plan.sha256] = facade.upload_reference(plan.path, name)
        by_node[plan.node_id] = stored_as[plan.sha256]
        attempt.uploads.append(
            Upload(
                node_id=plan.node_id,
                image=plan.image,
                sha256=evidence.DIGEST_PREFIX + plan.sha256,
                uploaded_as=stored_as[plan.sha256],
            )
        )
    return by_node


def _render(
    attempt: _Attempt,
    facade: RunFacade,
    graph: ApiWorkflow,
    plans: tuple[ImageUpload, ...],
    started: float,
) -> None:
    submitted = wire_images(graph, _upload_all(attempt, facade, plans))
    attempt.record("running")
    prompt_id = facade.submit(submitted)
    remaining = max(attempt.request.deadline_seconds - (time.monotonic() - started), 0.0)
    outcome = facade.await_completion(prompt_id, timeout_s=remaining)
    if outcome.error is not None:
        error = outcome.error
        attempt.fail(
            "execution_error",
            "candidate",
            f"{error.node_type} (node {error.node_id}) failed: {error.message}",
        )
        return
    if outcome.status != "success":
        attempt.fail(
            "execution_error", "candidate", f"The run ended with status {outcome.status!r}."
        )
        return
    _collect(attempt, facade, prompt_id, list(expected_outputs(graph)))


def _collect(attempt: _Attempt, facade: RunFacade, prompt_id: str, expected: list[str]) -> None:
    """Retain every output of the expected nodes; each slot with none stays missing."""
    refs = facade.run_outputs(prompt_id)
    request = attempt.request
    for node_id in expected:
        for index, ref in enumerate(ref for ref in refs if ref.node_id == node_id):
            _retain(attempt, facade, ref, index)
    missing = [slot for slot in attempt.slots.values() if slot.status == "missing"]
    usable = any(slot.status == "decoded" for slot in attempt.slots.values())
    for slot in missing:
        if usable:
            attempt.fail(
                "partial_output",
                "candidate",
                f"ComfyUI produced no file for output {slot.node_id} (slot {slot.output_id}); "
                "the other outputs are kept.",
                slot.output_id,
            )
        else:
            attempt.fail(
                "no_usable_output",
                "candidate",
                f"ComfyUI produced no file for output {slot.node_id} (slot {slot.output_id}) "
                f"and no usable output remains in execution {request.execution_id}.",
                slot.output_id,
            )


def _retain(attempt: _Attempt, facade: RunFacade, ref: OutputRef, index: int) -> None:
    request = attempt.request
    with tempfile.TemporaryDirectory() as scratch:
        fetched = facade.fetch_output(ref, Path(scratch))
        data = fetched.read_bytes()
    reference = evidence.store_output(
        request.evidence_dir, attempt.sample_index, ref.node_id, index, fetched.name, data
    )
    probe = probe_image(request.evidence_dir.joinpath(*reference.path.split("/")))
    slot_id = evidence.output_id(attempt.sample_index, ref.node_id, index)
    attempt.slots[slot_id] = Slot(
        output_id=slot_id,
        node_id=ref.node_id,
        output_index=index,
        status="decoded" if probe.decoded else "undecodable",
        path=reference.path,
    )
    attempt.outputs.append(
        OutputRecord(
            output_id=slot_id,
            sample_id=attempt.sample_id,
            media_type=reference.media_type,
            evidence=reference,
        )
    )
    attempt.record("running")

