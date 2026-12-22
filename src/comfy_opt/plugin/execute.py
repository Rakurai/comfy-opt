"""The plugin's `execute` hook: render the requested samples of the workflow and retain their
evidence.

A request naming no valid samples is refused before the evidence directory is claimed. The
directory is claimed next, so an attempt that fails early still leaves its status record. Each
sample submits the workflow with its seed inputs realized (`plugin.sampling`) and project image
loaders reading the stored copy of their image, for that submission only.

The hook decides nothing about retries or repairs: a fault it can classify becomes a failure
fact, any other fault is recorded as a `failed` status and propagates. Pure of the plugin class:
it takes the facade opener as an argument.
"""

from __future__ import annotations

import logging
import tempfile
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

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
from pydantic import JsonValue

from comfy_opt.catalog_check import CatalogSource
from comfy_opt.comfy_client import ComfyUnreachableError, OutputRef, RunOutcome
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.media import probe_image
from comfy_opt.core.project_images import ImageUpload, plan_uploads
from comfy_opt.core.workflow_file import WORKFLOW_FILE, expected_outputs, read_workflow, wire_images
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.plugin import evidence
from comfy_opt.plugin.evidence import SampleSeeds, Slot, StatusRecord, Upload
from comfy_opt.plugin.sampling import SeedInput, plan_sample, sample_indices, seed_inputs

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
    samples: list[SampleRecord] = field(default_factory=list)
    seeded: list[SampleSeeds] = field(default_factory=list)
    limitation: Literal["single_realization"] | None = None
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
                state=state,
                uploads=tuple(self.uploads),
                slots=tuple(self.slots.values()),
                samples=tuple(self.seeded),
            ),
        )

    def finish(self) -> ExecutionResult:
        usable = any(slot.status == "decoded" for slot in self.slots.values())
        self.record("failed" if self.failures and not usable else "complete")
        samples = self.samples or [SampleRecord(sample_id=self.sample_id, index=self.sample_index)]
        return ExecutionResult(
            samples=samples,
            outputs=self.outputs,
            sampling_limitation=self.limitation,
            failures=self.failures,
        )


def execute_sample(
    request: ExecutionRequest, connect: Connect, default_url: str, url_name: str
) -> ExecutionResult:
    """Render the samples `request` names and return what they left in the evidence directory."""
    if request.first_sample_index < 1 or request.count < 1:
        raise ComfyOptError(
            "invalid_sampling",
            f"first_sample_index {request.first_sample_index} and count {request.count} must "
            "both be at least 1",
            {"first_sample_index": request.first_sample_index, "count": request.count},
        )
    started = time.monotonic()
    evidence.claim(request.evidence_dir)
    attempt = _Attempt(request, request.first_sample_index)
    try:
        graph = read_workflow(request.project_dir)
        plans = plan_uploads(request.project_dir, graph)
    except ComfyOptError as error:
        attempt.fail("invalid_candidate", "candidate", _unreadable(error))
        return attempt.finish()
    _expect_slots(attempt, graph, seed_inputs(graph, None))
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


def _expect_slots(attempt: _Attempt, graph: ApiWorkflow, inputs: tuple[SeedInput, ...]) -> None:
    """Hold a missing slot for each expected output of each sample the request renders."""
    request = attempt.request
    attempt.slots.clear()
    for index in sample_indices(request.first_sample_index, request.count, inputs):
        for node_id in expected_outputs(graph):
            slot_id = evidence.output_id(index, node_id, 0)
            attempt.slots[slot_id] = Slot(
                output_id=slot_id, node_id=node_id, output_index=0, status="missing"
            )


def _catalog(facade: CatalogSource, graph: ApiWorkflow) -> NodeCatalog | None:
    """The node catalog for the graph's classes, or None when ComfyUI cannot give it (an
    unreachable ComfyUI still ends the attempt)."""
    classes = {n["class_type"] for n in graph.values() if isinstance(n.get("class_type"), str)}
    try:
        return facade.node_catalog(classes)
    except ComfyUnreachableError:
        raise
    except ComfyOptError as error:
        _LOG.warning("node catalog unavailable (%s); seed inputs found by name", error.code)
        return None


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
    facade: ComfyFacade,
    graph: ApiWorkflow,
    plans: tuple[ImageUpload, ...],
    started: float,
) -> None:
    request = attempt.request
    inputs = seed_inputs(graph, _catalog(facade, graph))
    if not inputs:
        attempt.limitation = "single_realization"
    _expect_slots(attempt, graph, inputs)
    stored = _upload_all(attempt, facade, plans)
    expected = list(expected_outputs(graph))
    for index in sample_indices(request.first_sample_index, request.count, inputs):
        attempt.sample_index = index
        plan = plan_sample(graph, inputs, index)
        attempt.samples.append(
            SampleRecord(
                sample_id=attempt.sample_id,
                index=index,
                realized_inputs=dict[str, JsonValue](plan.realized_inputs),
            )
        )
        attempt.seeded.append(
            SampleSeeds(sample_id=attempt.sample_id, index=index, seeds=plan.realized_inputs)
        )
        attempt.record("running")
        prompt_id = facade.submit(wire_images(plan.graph, stored))
        remaining = max(request.deadline_seconds - (time.monotonic() - started), 0.0)
        outcome = facade.await_completion(prompt_id, timeout_s=remaining)
        if outcome.error is not None:
            error = outcome.error
            attempt.fail(
                "execution_error",
                "candidate",
                f"{error.node_type} (node {error.node_id}) failed: {error.message}",
            )
        elif outcome.status != "success":
            attempt.fail(
                "execution_error", "candidate", f"The run ended with status {outcome.status!r}."
            )
        else:
            _collect(attempt, facade, prompt_id, expected)
    _decide_missing(attempt)


def _collect(attempt: _Attempt, facade: RunFacade, prompt_id: str, expected: list[str]) -> None:
    """Retain every output of the expected nodes; each slot with none stays missing."""
    refs = facade.run_outputs(prompt_id)
    for node_id in expected:
        for index, ref in enumerate(ref for ref in refs if ref.node_id == node_id):
            _retain(attempt, facade, ref, index)


def _decide_missing(attempt: _Attempt) -> None:
    """After the last sample, name each slot still missing: a `partial_output` while any decoded
    output remains in the execution, `no_usable_output` otherwise. A sample whose run already
    failed has its `execution_error` fact; its slots add none."""
    failed = {
        fact.subject.sample_id
        for fact in attempt.failures
        if fact.kind == "execution_error" and fact.subject is not None
    }
    usable = any(slot.status == "decoded" for slot in attempt.slots.values())
    for slot in attempt.slots.values():
        if slot.status != "missing":
            continue
        attempt.sample_index = _sample_of(slot.output_id)
        if attempt.sample_id in failed:
            continue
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
                f"and no usable output remains in execution {attempt.request.execution_id}.",
                slot.output_id,
            )


def _sample_of(output_id: str) -> int:
    return int(output_id.split("/", 1)[0].removeprefix("sample-"))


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

