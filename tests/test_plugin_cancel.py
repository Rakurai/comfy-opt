"""R5, R6 (H15) of slice 234: cancel stops an abandoned execution's job, and a later call that
starts while it stops waits its turn.

Optimus abandons a call by leaving its thread running, so each execution here runs in a thread
and a fake wait that blocks until its job is stopped stands for ComfyUI rendering. Behavior is
that of the specification section "Failures settled in slice 234", "Bounded work and cancel".
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from clo.models.plugin import ExecutionResult

from tests.support.plugin import COMFYUI_URL, execution_request, make_plugin, workflow_project
from tests.support.plugin_runs import WAIT_S, StoppableSource, wait_until

ENVIRONMENT = {"COMFYUI_URL": COMFYUI_URL}


class Call:
    """One `execute` running in its own thread, as Optimus runs a hook."""

    def __init__(self, plugin: Any, request: Any) -> None:
        self.result: ExecutionResult | None = None
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, args=(plugin, request), daemon=True)
        self.thread.start()

    def _run(self, plugin: Any, request: Any) -> None:
        try:
            self.result = plugin.execute(request)
        except BaseException as error:  # noqa: BLE001 - handed to the asserting thread
            self.error = error

    def finished(self) -> ExecutionResult:
        self.thread.join(WAIT_S)
        assert not self.thread.is_alive(), "the execution never returned"
        assert self.error is None, self.error
        assert self.result is not None
        return self.result


def start(
    plugin: Any,
    tmp_path: Path,
    name: str,
    execution_id: str,
    *,
    count: int = 1,
    deadline: float = 120.0,
) -> tuple[Call, Path]:
    evidence_dir = tmp_path / name
    request = execution_request(
        workflow_project(tmp_path, name), evidence_dir, count=count, deadline_seconds=deadline
    ).model_copy(update={"execution_id": execution_id})
    return Call(plugin, request), evidence_dir


def state(evidence_dir: Path) -> str:
    return str(json.loads((evidence_dir / "status.json").read_text())["state"])


def test_cancel_stops_the_job_of_the_abandoned_execution_and_it_submits_nothing_more(
    tmp_path: Path,
) -> None:
    source = StoppableSource(blocking={"prompt-1"})
    plugin = make_plugin(source)
    call, evidence_dir = start(plugin, tmp_path, "first", "exec-1", count=3)
    wait_until(lambda: "prompt-1" in source.entered and source.entered["prompt-1"].is_set())

    assert plugin.cancel("exec-1", ENVIRONMENT) is None

    call.finished()
    assert source.stops == [("dequeue", "prompt-1"), ("interrupt", "prompt-1")]
    assert source.count("submit") == 1
    assert state(evidence_dir) == "failed"


def test_cancel_of_an_execution_not_in_flight_does_nothing(tmp_path: Path) -> None:
    source = StoppableSource()
    plugin = make_plugin(source)
    start(plugin, tmp_path, "done", "exec-1")[0].finished()

    assert plugin.cancel("exec-1", ENVIRONMENT) is None
    assert plugin.cancel("never-ran", ENVIRONMENT) is None

    assert source.stops == []


def test_cancel_raises_nothing_when_the_stop_itself_fails(tmp_path: Path) -> None:
    source = StoppableSource(blocking={"prompt-1"}, stop_fault=RuntimeError("queue unreadable"))
    plugin = make_plugin(source)
    call, _ = start(plugin, tmp_path, "first", "exec-1")
    wait_until(lambda: "prompt-1" in source.entered and source.entered["prompt-1"].is_set())

    assert plugin.cancel("exec-1", ENVIRONMENT) is None

    source.release("prompt-1")
    call.finished()


def test_a_later_execution_starts_after_the_abandoned_job_ends_and_never_stops_the_wrong_job(
    tmp_path: Path,
) -> None:
    source = StoppableSource(blocking={"prompt-1"})
    plugin = make_plugin(source)
    first, _ = start(plugin, tmp_path, "first", "exec-1")
    wait_until(lambda: "prompt-1" in source.entered and source.entered["prompt-1"].is_set())
    second, second_evidence = start(plugin, tmp_path, "second", "exec-2")

    time.sleep(0.3)
    assert source.count("submit") == 1

    plugin.cancel("exec-1", ENVIRONMENT)
    first.finished()
    rendered = second.finished()

    assert source.count("submit") == 2
    assert {prompt for _, prompt in source.stops} == {"prompt-1"}
    assert rendered.failures == []
    assert [o.sample_id for o in rendered.outputs] == ["sample-1"]
    assert state(second_evidence) == "complete"


def test_the_wait_for_an_earlier_job_is_inside_the_later_requests_deadline(
    tmp_path: Path,
) -> None:
    source = StoppableSource(blocking={"prompt-1"})
    plugin = make_plugin(source)
    first, _ = start(plugin, tmp_path, "first", "exec-1")
    wait_until(lambda: "prompt-1" in source.entered and source.entered["prompt-1"].is_set())
    second, second_evidence = start(plugin, tmp_path, "second", "exec-2", deadline=1.0)

    waited = second.finished()

    [fact] = waited.failures
    assert (fact.kind, fact.responsibility) == ("service_unavailable", "infrastructure")
    assert fact.subject is not None and fact.subject.sample_id is None
    assert source.count("submit") == 1
    assert state(second_evidence) == "failed"
    plugin.cancel("exec-1", ENVIRONMENT)
    first.finished()
