"""R2, R3 and R7: the facade calls a run's collection needs, and its reading of a rejection.

Responses are shaped from the pinned release's source (`get_history` `list`, `get_image` `get`,
`upload_image` `image`, `get_system_stats` `logs`, the `enqueue_workflow` error envelope, the
`queue` `status` error object); none was exercised live. The history answer is markdown, so the
parse is pinned here against the exact lines `formatHistoryEntry` writes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError, ExecutionError, OutputRef
from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from tests.support.mcp_fakes import (
    ENQUEUE,
    GET_IMAGE,
    HISTORY,
    QUEUE_STATUS,
    UPLOAD,
    Reply,
    ScriptedSession,
    client_over,
    connection_error,
    enqueue_rejection,
    history_entry,
    job_status,
    reply,
    saved_image,
    uploaded,
)

GRAPH: dict[str, Any] = {"3": {"class_type": "KSampler", "inputs": {"seed": 42}}}


def test_run_outputs_lists_each_media_file_by_node_in_the_histories_order() -> None:
    text = history_entry(
        "p1", {"9": ["ComfyUI_00001_.png", "ComfyUI_00002_.png"], "20": ["x.png", "out_F/a.png"]}
    )
    session = ScriptedSession({HISTORY: lambda _a: reply(text)})
    with client_over(session) as client:
        refs = client.run_outputs("p1")

    assert session.calls == [("get_history", {"action": "list", "prompt_id": "p1"})]
    assert refs == (
        OutputRef("9", "images", "", "ComfyUI_00001_.png", "output"),
        OutputRef("9", "images", "", "ComfyUI_00002_.png", "output"),
        OutputRef("20", "images", "", "x.png", "output"),
        OutputRef("20", "images", "out_F", "a.png", "output"),
    )


def test_a_node_with_media_and_other_keys_is_read_from_its_indented_lines() -> None:
    text = "\n".join(
        [
            "## Execution: p1",
            "**Status**: success | Completed: true",
            "",
            "### Outputs (2 nodes)",
            "- Node 9:",
            "  - images → **a.png (type=output), b.png (type=temp)**",
            "  - animated: false",
            "- Node 12: (empty output object)",
        ]
    )
    session = ScriptedSession({HISTORY: lambda _a: reply(text)})
    with client_over(session) as client:
        refs = client.run_outputs("p1")

    assert [(r.node_id, r.filename, r.type) for r in refs] == [
        ("9", "a.png", "output"),
        ("9", "b.png", "temp"),
    ]


def test_a_finished_run_with_no_outputs_is_an_empty_listing() -> None:
    text = "## Execution: p1\n**Status**: success | Completed: true"
    session = ScriptedSession({HISTORY: lambda _a: reply(text)})
    with client_over(session) as client:
        assert client.run_outputs("p1") == ()


@pytest.mark.parametrize(
    "text", ["No history found for prompt p1.", "No execution history available.", "<html>"]
)
def test_a_history_that_does_not_know_the_run_is_reported_never_empty(text: str) -> None:
    session = ScriptedSession({HISTORY: lambda _a: reply(text)})
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.run_outputs("p1")

    assert raised.value.code == "comfy_response_unrecognized"
    assert raised.value.code in ERROR_CODES


def test_fetch_output_asks_for_the_file_into_the_directory_and_returns_where_it_landed(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "outputs" / "9-0"

    def save(arguments: dict[str, Any]) -> Reply:
        Path(arguments["save_dir"]).mkdir(parents=True, exist_ok=True)
        saved = Path(arguments["save_dir"]) / arguments["filename"]
        saved.write_bytes(b"bytes")
        return saved_image(str(saved))

    session = ScriptedSession({GET_IMAGE: save})
    ref = OutputRef("9", "images", "out_F", "a.png", "temp")
    with client_over(session) as client:
        path = client.fetch_output(ref, dest)

    [(tool, arguments)] = session.calls
    assert tool == "get_image"
    assert arguments["action"] == "get"
    assert (arguments["filename"], arguments["subfolder"], arguments["type"]) == (
        "a.png",
        "out_F",
        "temp",
    )
    assert Path(arguments["save_dir"]).is_absolute()
    assert Path(arguments["save_dir"]) == dest
    assert path == dest / "a.png"
    assert path.read_bytes() == b"bytes"


def test_a_fetch_that_saved_nothing_is_reported_not_returned(tmp_path: Path) -> None:
    session = ScriptedSession(
        {GET_IMAGE: lambda _a: reply("NOT SAVED. The image was fetched but writing failed.")}
    )
    ref = OutputRef("9", "images", "", "a.png", "output")
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.fetch_output(ref, tmp_path / "d")

    assert raised.value.code == "comfy_response_unrecognized"


def test_upload_reference_names_the_source_file_and_returns_the_name_the_server_reports(
    tmp_path: Path,
) -> None:
    source = tmp_path / "ref.png"
    source.write_bytes(b"x")
    session = ScriptedSession({UPLOAD: lambda _a: reply(uploaded("sub/ref (1).png"))})
    with client_over(session) as client:
        stored = client.upload_reference(source, "ref.png")

    assert stored == "sub/ref (1).png"
    assert session.calls == [
        ("upload_image", {"action": "image", "source_path": str(source), "filename": "ref.png"})
    ]


def test_a_graph_comfyui_rejects_is_a_rejection_carrying_its_node_errors() -> None:
    node_errors = {
        "4": {"class_type": "CheckpointLoaderSimple", "errors": [{"type": "value_not_in_list"}]}
    }
    answer = enqueue_rejection(
        "ComfyUI rejected the workflow (400): Prompt outputs failed", node_errors
    )
    session = ScriptedSession({ENQUEUE: lambda _a: answer})
    with client_over(session) as client, pytest.raises(ComfyOptError) as raised:
        client.submit(GRAPH)

    assert not isinstance(raised.value, ComfyUnreachableError)
    assert raised.value.code == "comfy_rejected"
    assert "rejected the workflow" in raised.value.message
    assert "value_not_in_list" in json.dumps(raised.value.details)


def test_a_connection_fault_on_submit_is_still_unreachable() -> None:
    answer = connection_error("ComfyUI /prompt returned 502")
    session = ScriptedSession({ENQUEUE: lambda _a: answer})
    with client_over(session) as client, pytest.raises(ComfyUnreachableError):
        client.submit(GRAPH)


def test_a_finished_run_that_errored_reports_the_failed_node() -> None:
    error = {
        "node_id": "3",
        "node_type": "KSampler",
        "exception_message": "CUDA out of memory",
        "exception_type": "OutOfMemoryError",
        "current_inputs": {"text": "CONFIDENTIAL"},
    }
    session = ScriptedSession(
        {QUEUE_STATUS: lambda _a: reply(job_status(done=True, status_str="error", error=error))}
    )
    with client_over(session) as client:
        outcome = client.await_completion("p1", poll_s=0)

    assert outcome.status == "error"
    assert outcome.error == ExecutionError(
        "3", "KSampler", "CUDA out of memory", "OutOfMemoryError"
    )
    assert "CONFIDENTIAL" not in repr(outcome)
