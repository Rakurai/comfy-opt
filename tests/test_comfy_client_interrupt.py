"""R6 (H15) and R1's memory fact: the facade stops one job and reports a memory failure.

Responses are shaped from the pinned server's source (`queue` `cancel` and `cancel_queued`, and
`queue` `status` with an `error` object). The facade names a prompt and never asks the server to
clear the queue. Behavior is that of the specification section "Failures settled in slice 234".
Each marker below goes with the facade method or field the task adds.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.support.mcp_fakes import (
    QUEUE_STATUS,
    Handler,
    ScriptedSession,
    client_over,
    job_status,
    reply,
)

CANCEL = ("queue", "cancel")
CANCEL_QUEUED = ("queue", "cancel_queued")


def failed_status(**error: Any) -> str:
    return job_status(
        done=True,
        status_str="error",
        error={
            "node_id": "3",
            "node_type": "KSampler",
            "exception_message": "Allocation on device 0 would exceed allowed memory",
            "exception_type": "OutOfMemoryError",
            "traceback": "Traceback (most recent call last): ...",
            "current_inputs": {"text": "CONFIDENTIAL PROMPT"},
            **error,
        },
    )


def test_dequeue_removes_the_named_pending_job_and_reports_it_settled() -> None:
    session = ScriptedSession(
        {CANCEL_QUEUED: lambda _a: reply("Queued job prompt-7 removed successfully.")}
    )
    with client_over(session) as client:
        settled = client.dequeue("prompt-7")  # type: ignore[attr-defined]

    assert settled is True
    assert session.calls == [("queue", {"action": "cancel_queued", "prompt_id": "prompt-7"})]


def test_interrupt_stops_the_named_job_and_never_clears_the_queue() -> None:
    session = ScriptedSession(
        {CANCEL: lambda _a: reply("Interrupted the running job (prompt-7).")}
    )
    with client_over(session) as client:
        settled = client.interrupt("prompt-7")  # type: ignore[attr-defined]

    assert settled is True
    assert session.calls == [("queue", {"action": "cancel", "prompt_id": "prompt-7"})]


@pytest.mark.parametrize("method", ["dequeue", "interrupt"])
def test_a_stop_the_server_flags_as_unsettled_is_reported_false_and_does_not_raise(
    method: str,
) -> None:
    unsettled: dict[tuple[str, str], Handler] = {
        CANCEL: lambda _a: reply("The job is wedged; restart ComfyUI.", is_error=True),
        CANCEL_QUEUED: lambda _a: reply("Queued job prompt-7 was NOT removed.", is_error=True),
    }
    with client_over(ScriptedSession(unsettled)) as client:
        assert getattr(client, method)("prompt-7") is False


def test_a_run_that_failed_for_memory_says_so() -> None:
    session = ScriptedSession({QUEUE_STATUS: lambda _a: reply(failed_status(is_oom=True))})
    with client_over(session) as client:
        outcome = client.await_completion("prompt-7", poll_s=0)

    assert outcome.error is not None
    assert outcome.error.is_oom is True  # type: ignore[attr-defined]


def test_a_node_error_that_is_not_memory_is_not_reported_as_memory() -> None:
    session = ScriptedSession({QUEUE_STATUS: lambda _a: reply(failed_status(is_oom=False))})
    silent = ScriptedSession({QUEUE_STATUS: lambda _a: reply(failed_status())})
    with client_over(session) as client:
        outcome = client.await_completion("prompt-7", poll_s=0)
    with client_over(silent) as client:
        absent = client.await_completion("prompt-7", poll_s=0)

    assert outcome.error is not None and absent.error is not None
    assert outcome.error.is_oom is False  # type: ignore[attr-defined]
    assert absent.error.is_oom is False  # type: ignore[attr-defined]
    assert "CONFIDENTIAL" not in repr(outcome) + repr(absent)
