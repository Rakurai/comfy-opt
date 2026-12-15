"""R5 and R6 support: submitting a graph, waiting for it, and the server's `strip` conversion.

These are the facade operations the live checks drive. Responses are shaped from the pinned
server's source (`enqueue_workflow` `enqueue`, `queue` `status`, `get_workflow` `strip`). The
history read, output retrieval, upload and logs the runner needs are in
`test_comfy_client_run_records.py`; the live seed check still reads ComfyUI's own `/history`
record as its independent oracle.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from tests.support.mcp_fakes import (
    ENQUEUE,
    QUEUE_STATUS,
    STRIP,
    ScriptedSession,
    client_over,
    enqueued,
    job_status,
    reply,
    statuses_in_turn,
    stripped,
)
from tests.support.ui import load_fixture

GRAPH: dict[str, Any] = {
    "3": {"class_type": "KSampler", "inputs": {"seed": 42, "steps": 4}},
}


def test_submit_sends_the_graph_exactly_and_returns_the_prompt_id() -> None:
    session = ScriptedSession({ENQUEUE: lambda _a: reply(enqueued("prompt-7"))})
    with client_over(session) as client:
        prompt_id = client.submit(GRAPH)

    assert prompt_id == "prompt-7"
    assert session.calls == [("enqueue_workflow", {"action": "enqueue", "workflow": GRAPH})]


def test_submit_reports_outputs_the_server_accepted_the_request_but_rejected() -> None:
    rejected = {"9": {"errors": [{"type": "value_not_in_list"}]}}
    session = ScriptedSession(
        {ENQUEUE: lambda _a: reply(enqueued("prompt-7", rejected_outputs=rejected))}
    )
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.submit(GRAPH)

    assert raised.value.code == "comfy_rejected"
    assert raised.value.code in ERROR_CODES
    assert "9" in str(raised.value.details["rejected_outputs"])


def test_submit_with_no_prompt_id_in_the_answer_is_reported_not_guessed() -> None:
    session = ScriptedSession({ENQUEUE: lambda _a: reply('{"status": "enqueued"}')})
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.submit(GRAPH)

    assert raised.value.code == "comfy_response_unrecognized"
    assert raised.value.code in ERROR_CODES


def test_submit_tool_error_is_a_typed_unreachable_error() -> None:
    session = ScriptedSession({ENQUEUE: lambda _a: reply("ECONNREFUSED", is_error=True)})
    with client_over(session) as client, pytest.raises(ComfyUnreachableError):
        client.submit(GRAPH)


def test_await_polls_until_the_job_is_done_and_reports_its_status() -> None:
    session = ScriptedSession(
        {
            QUEUE_STATUS: statuses_in_turn(
                job_status(pending=True),
                job_status(running=True),
                job_status(done=True, status_str="success"),
            )
        }
    )
    with client_over(session) as client:
        outcome = client.await_completion("prompt-7", timeout_s=5, poll_s=0)

    assert (outcome.prompt_id, outcome.status) == ("prompt-7", "success")
    assert session.calls == [("queue", {"action": "status", "prompt_id": "prompt-7"})] * 3


def test_await_reports_a_failed_run_as_an_outcome_not_an_exception() -> None:
    session = ScriptedSession(
        {QUEUE_STATUS: statuses_in_turn(job_status(done=True, status_str="error"))}
    )
    with client_over(session) as client:
        outcome = client.await_completion("prompt-7", timeout_s=5, poll_s=0)

    assert outcome.status == "error"


def test_a_prompt_comfyui_has_no_record_of_is_never_a_completion() -> None:
    lost = job_status(found=False, message="ComfyUI has no record of this prompt")
    session = ScriptedSession({QUEUE_STATUS: statuses_in_turn(lost)})
    started = time.monotonic()
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.await_completion("prompt-7", timeout_s=0.2, poll_s=0.01)

    assert raised.value.code == "run_timeout"
    assert raised.value.code in ERROR_CODES
    assert raised.value.details["prompt_id"] == "prompt-7"
    assert time.monotonic() - started < 5


def test_await_tool_error_is_a_typed_unreachable_error() -> None:
    session = ScriptedSession({QUEUE_STATUS: lambda _a: reply("ECONNREFUSED", is_error=True)})
    with client_over(session) as client, pytest.raises(ComfyUnreachableError):
        client.await_completion("prompt-7", timeout_s=1, poll_s=0)


def test_strip_returns_the_server_graph_from_the_second_block_and_keeps_the_notes() -> None:
    ui = load_fixture("conversion_13_ui.json")
    api = load_fixture("conversion_13_frontend_api.json")
    summary = "Stripped to 11 nodes\nNode types: 2x CLIPTextEncode"
    session = ScriptedSession({STRIP: lambda _a: stripped(summary, api)})
    with client_over(session) as client:
        result = client.strip_workflow(ui)

    assert result.graph == api
    assert "Stripped to 11 nodes" in result.notes
    assert session.calls == [("get_workflow", {"action": "strip", "graph": ui, "format": "api"})]


@pytest.mark.parametrize(
    "blocks",
    [
        ("only a summary, no graph",),
        ("Stripped to 1 nodes", "this is not json"),
        ("Stripped to 1 nodes", "[1, 2]"),
    ],
)
def test_strip_answer_without_a_graph_is_reported_not_guessed(blocks: tuple[str, ...]) -> None:
    session = ScriptedSession({STRIP: lambda _a: reply(*blocks)})
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.strip_workflow({"nodes": [], "links": []})

    assert raised.value.code == "comfy_response_unrecognized"
    assert not isinstance(raised.value, ComfyUnreachableError)
