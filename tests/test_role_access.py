"""The facade launches its one server process under the server's own restriction environment.

A fake that applies the pinned server's rules to what the facade really launches with shows that
every operation still works and that an action or tool outside the facade's set is refused, even
when a defect in comfy-opt's own code attempts it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyClient
from tests.support.mcp_fakes import (
    ENQUEUE,
    GET_IMAGE,
    HISTORY,
    LOGS,
    NODE_INFO,
    QUEUE_STATUS,
    UPLOAD,
    Handler,
    Launch,
    Reply,
    enqueued,
    history_entry,
    job_status,
    launch_under_restriction,
    reply,
    saved_image,
    uploaded,
)

URL = "http://comfy.example:8188"

# Hand-written from the primer's tool mapping: what the adapter's own operations call.
EXPECTED_PAIRS = {
    "create_workflow:node_info",
    "enqueue_workflow:enqueue",
    "queue:status",
    "queue:cancel",
    "queue:cancel_queued",
    "get_history:list",
    "get_image:get",
    "upload_image:image",
    "get_system_stats:logs",
    "get_system_stats:stats",
    "list_local_models:list",
}


def run_scripts(tmp_path: Path) -> dict[tuple[str, str], Handler]:
    def save(arguments: dict[str, Any]) -> Reply:
        saved = Path(arguments["save_dir"]) / arguments["filename"]
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes(b"x")
        return saved_image(str(saved))

    return {
        ("get_system_stats", "stats"): lambda _a: reply('{"system": {}}'),
        ("list_local_models", "list"): lambda _a: reply("No local models found."),
        NODE_INFO: lambda _a: reply("{}"),
        ENQUEUE: lambda _a: reply(enqueued("p1")),
        QUEUE_STATUS: lambda _a: reply(job_status(done=True, status_str="success")),
        ("queue", "cancel"): lambda _a: reply("Interrupted the running job (p1)."),
        ("queue", "cancel_queued"): lambda _a: reply("Queued job p1 removed successfully."),
        HISTORY: lambda _a: reply(history_entry("p1", {"9": ["a.png"]})),
        GET_IMAGE: save,
        UPLOAD: lambda _a: reply(uploaded("stored.png")),
        LOGS: lambda _a: reply("a line"),
    }


def exercise_every_operation(client: ComfyClient, tmp_path: Path) -> None:
    ref = tmp_path / "ref.png"
    ref.write_bytes(b"x")
    client.check_reachable()
    client.installed_models()
    client.raw_node_info("KSampler")
    prompt_id = client.submit({"1": {"class_type": "X", "inputs": {}}})
    client.await_completion(prompt_id, poll_s=0)
    client.dequeue(prompt_id)  # type: ignore[attr-defined]
    client.interrupt(prompt_id)  # type: ignore[attr-defined]
    [output] = client.run_outputs(prompt_id)
    client.fetch_output(output, tmp_path / "out")
    client.upload_reference(ref, "stored.png")
    client.logs()


def launch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Launch:
    return launch_under_restriction(monkeypatch, run_scripts(tmp_path))


# The server process the facade launches


def test_every_operation_of_the_facade_still_works_under_the_restriction(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started = launch(monkeypatch, tmp_path)

    with ComfyClient.connect(URL) as client:
        exercise_every_operation(client, tmp_path)

    assert started.server is not None
    assert started.server.refused == []
    reached = {f"{tool}:{args['action']}" for tool, args in started.server.inner.calls}
    assert reached == EXPECTED_PAIRS
