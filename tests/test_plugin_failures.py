"""R1 to R4, R7 of slice 234: execute reports what happened as failure facts, keeps a fault on
the samples it belongs to, and writes no credential.

ComfyUI is the scripted fake facade. Behavior is that of the specification section "Failures
settled in slice 234", whose table gives each cause its kind, responsibility and subject.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from clo.models.plugin import ExecutionResult, FailureFact

from comfy_opt.comfy_client import ComfyUnreachableError, ExecutionError, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from tests.support.plugin import execution_request, make_plugin, workflow_project
from tests.support.run_source import FakeRunSource

ALLOCATION = "Allocation on device 0 would exceed allowed memory (tried 24.00 GiB)"
REJECTION = (
    "ComfyUI rejected the workflow (400)\n"
    "- KSampler (node 3): Value not in list: sampler_name: 'euler_x' not in ['euler']"
)


def rejected() -> ComfyOptError:
    return ComfyOptError(
        "comfy_rejected",
        REJECTION,
        {"status": 400, "node_errors": {"3": {"errors": [{"type": "value_not_in_list"}]}}},
    )


def node_error(message: str = ALLOCATION, exception_type: str = "RuntimeError") -> ExecutionError:
    return ExecutionError("3", "KSampler", message, exception_type)


def memory_error() -> ExecutionError:
    args = ("3", "KSampler", ALLOCATION, "OutOfMemoryError")
    return ExecutionError(*args, is_oom=True)  # type: ignore[call-arg]


def run(
    tmp_path: Path, source: FakeRunSource, *, count: int = 1
) -> tuple[ExecutionResult, Path]:
    evidence_dir = tmp_path / "evidence"
    request = execution_request(workflow_project(tmp_path), evidence_dir, count=count)
    return make_plugin(source).execute(request), evidence_dir


def slots(evidence_dir: Path) -> dict[str, str]:
    document = json.loads((evidence_dir / "status.json").read_text())
    return {slot["output_id"]: slot["status"] for slot in document["slots"]}


def state(evidence_dir: Path) -> str:
    return str(json.loads((evidence_dir / "status.json").read_text())["state"])


def only(result: ExecutionResult) -> FailureFact:
    [fact] = result.failures
    return fact


# R1, R3: a graph ComfyUI rejects


def test_a_rejected_graph_is_an_invalid_candidate_at_the_execution_naming_the_node(
    tmp_path: Path,
) -> None:
    result, evidence_dir = run(
        tmp_path, FakeRunSource(faults={"submit": rejected()}), count=2
    )

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("invalid_candidate", "candidate")
    assert fact.subject is not None
    assert (fact.subject.execution_id, fact.subject.sample_id) == ("exec-1", None)
    assert fact.subject.output_id is None
    assert "node 3" in fact.message and "KSampler" in fact.message
    assert "Value not in list: sampler_name" in fact.message
    assert result.outputs == []
    assert slots(evidence_dir) == {"sample-1/9-0": "missing", "sample-2/9-0": "missing"}
    assert state(evidence_dir) == "failed"


def test_a_graph_rejected_after_an_earlier_sample_was_accepted_stays_on_its_sample(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(fault_at={"submit": (2, rejected())})

    result, evidence_dir = run(tmp_path, source, count=3)

    assert source.count("submit") == 3
    assert [o.sample_id for o in result.outputs] == ["sample-1", "sample-3"]
    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("invalid_candidate", "candidate")
    assert fact.subject is not None and fact.subject.sample_id == "sample-2"
    assert slots(evidence_dir)["sample-2/9-0"] == "missing"
    assert state(evidence_dir) == "complete"


# R1, R3: a node that fails at runtime


def test_a_runtime_node_failure_reports_the_node_and_comfyuis_own_message(tmp_path: Path) -> None:
    failed = RunOutcome("p", "error", node_error(exception_type="ValueError"))
    source = FakeRunSource(outcome=failed)

    result, evidence_dir = run(tmp_path, source)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("execution_error", "candidate")
    assert fact.subject is not None and fact.subject.sample_id == "sample-1"
    assert "node 3" in fact.message and ALLOCATION in fact.message
    assert fact.diagnostic == "ValueError"
    assert state(evidence_dir) == "failed"


def test_a_message_and_a_diagnostic_are_bounded_and_keep_their_beginning(
    tmp_path: Path,
) -> None:
    long_message = "Boom: " + "x" * 5000
    error = ExecutionError("3", "KSampler", long_message, "E" * 3000)
    source = FakeRunSource(outcome=RunOutcome("p", "error", error))

    result, _ = run(tmp_path, source)

    fact = only(result)
    assert len(fact.message) <= 500
    assert "Boom: xxx" in fact.message
    assert fact.diagnostic is not None and 0 < len(fact.diagnostic) <= 1000


def test_a_memory_failure_with_no_output_anywhere_is_the_candidates(tmp_path: Path) -> None:
    source = FakeRunSource(outcome=RunOutcome("p", "error", memory_error()))

    result, _ = run(tmp_path, source)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("resource_exhausted", "candidate")
    assert ALLOCATION in fact.message


def test_a_memory_failure_beside_a_decoded_output_is_the_environments(tmp_path: Path) -> None:
    outcomes = [RunOutcome("p", "error", memory_error()), RunOutcome("p", "success")]

    result, evidence_dir = run(tmp_path, FakeRunSource(outcomes=outcomes), count=2)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("resource_exhausted", "infrastructure")
    assert fact.subject is not None and fact.subject.sample_id == "sample-1"
    assert [o.sample_id for o in result.outputs] == ["sample-2"]
    assert state(evidence_dir) == "complete"


# R7: a run that ends in a status no failing node explains


def test_a_run_ending_in_a_status_that_names_no_node_is_not_the_candidates(
    tmp_path: Path,
) -> None:
    outcomes = [RunOutcome("p", "error"), RunOutcome("p", "success")]

    result, evidence_dir = run(tmp_path, FakeRunSource(outcomes=outcomes), count=2)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("service_unavailable", "infrastructure")
    assert fact.subject is not None and fact.subject.sample_id == "sample-1"
    assert "'error'" in fact.message
    assert [o.sample_id for o in result.outputs] == ["sample-2"]
    assert slots(evidence_dir)["sample-1/9-0"] == "missing"


# R7: files that arrive but do not decode


def test_every_retained_file_undecodable_is_no_usable_output_for_each_slot(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(file_bytes={"ComfyUI_00001_.png": b"this is not an image"})

    result, evidence_dir = run(tmp_path, source, count=2)

    assert [(f.kind, f.responsibility) for f in result.failures] == [
        ("no_usable_output", "candidate")
    ] * 2
    assert [f.subject.output_id for f in result.failures if f.subject] == [
        "sample-1/9-0",
        "sample-2/9-0",
    ]
    assert all(f.diagnostic for f in result.failures)
    assert slots(evidence_dir) == {"sample-1/9-0": "undecodable", "sample-2/9-0": "undecodable"}
    assert state(evidence_dir) == "failed"


def test_an_undecodable_file_beside_a_decoded_output_is_a_partial_output(tmp_path: Path) -> None:
    source = FakeRunSource(
        outputs_by_run=[{"9": ("bad.png",)}, {"9": ("good.png",)}],
        file_bytes={"bad.png": b"junk"},
    )

    result, evidence_dir = run(tmp_path, source, count=2)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("partial_output", "candidate")
    assert fact.subject is not None and fact.subject.output_id == "sample-1/9-0"
    assert state(evidence_dir) == "complete"


# R1, R2: infrastructure faults are not the candidate's


def test_comfyui_lost_after_the_first_sample_is_one_infrastructure_fact_for_the_execution(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(fault_at={"submit": (2, ComfyUnreachableError("connection refused"))})

    result, evidence_dir = run(tmp_path, source, count=3)

    assert [o.sample_id for o in result.outputs] == ["sample-1"]
    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("service_unavailable", "infrastructure")
    assert fact.subject is not None and fact.subject.sample_id is None
    assert source.count("submit") == 2
    assert slots(evidence_dir) == {
        "sample-1/9-0": "decoded",
        "sample-2/9-0": "missing",
        "sample-3/9-0": "missing",
    }
    assert state(evidence_dir) == "complete"


def test_a_fault_the_hook_cannot_classify_still_propagates_and_marks_the_attempt_failed(
    tmp_path: Path,
) -> None:
    fault = ComfyOptError("comfy_response_unrecognized", "get_history answered with prose")
    source = FakeRunSource(faults={"run_outputs": fault})
    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"

    with pytest.raises(ComfyOptError) as raised:
        make_plugin(source).execute(execution_request(project, evidence_dir))

    assert raised.value is fault
    assert state(evidence_dir) == "failed"


# R4: no credential in anything the run writes


def test_a_credential_in_the_endpoint_address_reaches_no_fact_file_or_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    address = "http://operator:s3cret-token@comfy.test:8188/api?key=s3cret-token"
    reason = f"could not reach {address}: connection refused"
    fault = ComfyUnreachableError(reason, {"url": address})
    plugin = make_plugin(fail=fault)
    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"
    request = execution_request(project, evidence_dir, environment={"COMFYUI_URL": address})

    with caplog.at_level(logging.DEBUG):
        result = plugin.execute(request)

    written = "".join(
        path.read_text(errors="replace") for path in evidence_dir.rglob("*") if path.is_file()
    )
    everything = result.model_dump_json() + written + caplog.text
    assert only(result).kind == "service_unavailable"
    assert "s3cret" not in everything
    assert "operator:" not in everything
    assert address not in everything
