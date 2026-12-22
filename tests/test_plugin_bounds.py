"""R5 (X7) of slice 234: the whole execute call runs inside the request's deadline, and the one
wait the plugin itself bounds is declared and reported when it lapses.

ComfyUI is the stoppable fake facade. Behavior is that of the specification section "Failures
settled in slice 234", "Bounded work and cancel". The control's key, bounds and default are pinned
by that section.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import ExecutionResult, FailureFact

from comfy_opt.core.errors import ComfyOptError
from tests.support.plugin import (
    check_context,
    execution_request,
    make_plugin,
    workflow_project,
)
from tests.support.plugin_runs import StoppableSource

CONTROL = "sample_timeout_seconds"


def run(
    tmp_path: Path,
    source: StoppableSource,
    *,
    count: int = 1,
    deadline: float = 120.0,
    settings: dict[str, Any] | None = None,
) -> tuple[ExecutionResult, Path]:
    evidence_dir = tmp_path / "evidence"
    request = execution_request(
        workflow_project(tmp_path), evidence_dir, count=count, deadline_seconds=deadline
    )
    if settings is not None:
        request = request.model_copy(update={"settings": settings})
    return make_plugin(source).execute(request), evidence_dir


def only(result: ExecutionResult) -> FailureFact:
    [fact] = result.failures
    return fact


def slots(evidence_dir: Path) -> dict[str, str]:
    document = json.loads((evidence_dir / "status.json").read_text())
    return {slot["output_id"]: slot["status"] for slot in document["slots"]}


# The declaration


def test_describe_declares_the_per_sample_wait_as_the_one_execution_control() -> None:
    assert make_plugin().describe().execution_controls == [
        {
            "name": CONTROL,
            "type": "float",
            "default": 900.0,
            "bounds": {"min": 1.0, "max": 3600.0},
            "units": "seconds",
        }
    ]


def test_the_control_is_not_domain_configuration() -> None:
    [schema] = make_plugin().describe().configuration

    assert CONTROL not in schema["properties"]


def test_check_accepts_the_control_beside_the_domain_configuration(tmp_path: Path) -> None:
    project = workflow_project(tmp_path, "candidate")
    parent = workflow_project(tmp_path, "parent")

    objections = make_plugin().check("", check_context(project, parent, **{CONTROL: 30.0}))

    assert objections == []


# The wait each sample gets


def test_a_sample_waits_the_control_when_that_is_less_than_what_remains(tmp_path: Path) -> None:
    source = StoppableSource()

    run(tmp_path, source, count=2, settings={CONTROL: 5.0})

    assert source.timeouts == [5.0, 5.0]


def test_a_sample_waits_the_default_control_when_the_deadline_allows(tmp_path: Path) -> None:
    source = StoppableSource()

    run(tmp_path, source, deadline=10_000.0)

    assert source.timeouts == [900.0]


@pytest.mark.parametrize("value", [0.5, 3601, True, "10", None])
def test_a_control_outside_its_bounds_or_of_the_wrong_type_is_refused_before_any_work(
    tmp_path: Path, value: Any
) -> None:
    source = StoppableSource()
    evidence_dir = tmp_path / "evidence"
    request = execution_request(workflow_project(tmp_path), evidence_dir)
    request = request.model_copy(update={"settings": {CONTROL: value}})

    with pytest.raises(ComfyOptError) as raised:
        make_plugin(source).execute(request)

    assert raised.value.code == "invalid_settings"
    assert source.calls == []
    assert not evidence_dir.exists()


# A lapse of the plugin's own limit


def test_a_sample_that_outlasts_the_control_is_limit_exceeded_naming_the_wait(
    tmp_path: Path,
) -> None:
    source = StoppableSource(lapses={2})

    result, evidence_dir = run(tmp_path, source, count=3, settings={CONTROL: 5.0})

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("limit_exceeded", "candidate")
    assert fact.subject is not None and fact.subject.sample_id == "sample-2"
    assert CONTROL in fact.message and "5" in fact.message
    assert [o.sample_id for o in result.outputs] == ["sample-1", "sample-3"]
    assert source.count("submit") == 3
    assert slots(evidence_dir)["sample-2/9-0"] == "missing"


def test_the_job_the_plugin_gave_up_on_is_removed_and_interrupted(tmp_path: Path) -> None:
    source = StoppableSource(lapses={2})

    run(tmp_path, source, count=3, settings={CONTROL: 5.0})

    assert source.stops == [("dequeue", "prompt-2"), ("interrupt", "prompt-2")]


def test_a_stop_that_fails_does_not_change_what_is_reported(tmp_path: Path) -> None:
    fault = ComfyOptError("comfy_action_withheld", "queue:cancel is withheld")
    source = StoppableSource(lapses={1}, stop_fault=fault)

    result, _ = run(tmp_path, source, settings={CONTROL: 5.0})

    assert only(result).kind == "limit_exceeded"


# A lapse of the request deadline


def test_a_wait_that_runs_out_the_request_deadline_is_infrastructure_and_ends_the_attempt(
    tmp_path: Path,
) -> None:
    source = StoppableSource(lapses={2})

    result, evidence_dir = run(tmp_path, source, count=3, deadline=10.0)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("service_unavailable", "infrastructure")
    assert fact.subject is not None and fact.subject.sample_id is None
    assert "deadline" in fact.message
    assert source.count("submit") == 2
    assert [o.sample_id for o in result.outputs] == ["sample-1"]
    assert source.stops == [("dequeue", "prompt-2"), ("interrupt", "prompt-2")]
    assert slots(evidence_dir) == {
        "sample-1/9-0": "decoded",
        "sample-2/9-0": "missing",
        "sample-3/9-0": "missing",
    }


def test_nothing_is_submitted_when_no_deadline_remains(tmp_path: Path) -> None:
    source = StoppableSource()

    result, evidence_dir = run(tmp_path, source, count=2, deadline=0.0)

    fact = only(result)
    assert (fact.kind, fact.responsibility) == ("service_unavailable", "infrastructure")
    assert fact.subject is not None and fact.subject.sample_id is None
    assert source.count("submit") == 0
    assert json.loads((evidence_dir / "status.json").read_text())["state"] == "failed"
