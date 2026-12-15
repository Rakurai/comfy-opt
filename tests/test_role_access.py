"""R4: nothing an agent can reach queues, writes, installs, restarts or deletes.

Two mechanisms, tested apart. The facade launches its one server process under the server's own
restriction environment, and a fake that applies the pinned server's rules to what the facade
really launches with shows that every operation still works and that an action or tool outside
the facade's set is refused, even when a defect in comfy-opt's own code attempts it. Separately,
the registry of skills an agent may use is enumerated against the facade's operations.

Agents receive no read capabilities in this feature, so the registry is empty; the checker and
the facade's classification are what keep a later skill from wrapping a write.
"""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.errors import ComfyOptError
from tests.support.mcp_fakes import (
    ENQUEUE,
    GET_IMAGE,
    HISTORY,
    LOGS,
    NODE_INFO,
    QUEUE_STATUS,
    STRIP,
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
    stripped,
    uploaded,
)

URL = "http://comfy.example:8188"

# Hand-written from the primer's tool mapping: what the adapter's own operations call.
EXPECTED_PAIRS = {
    "create_workflow:node_info",
    "enqueue_workflow:enqueue",
    "queue:status",
    "get_history:list",
    "get_image:get",
    "upload_image:image",
    "get_system_stats:logs",
    "get_system_stats:stats",
    "list_local_models:list",
    "get_workflow:strip",
}
EXPECTED_TOOLS = {pair.split(":")[0] for pair in EXPECTED_PAIRS}

# What the facade must never attempt: each of these changes the machine or leaves it.
WITHHELD_CALLS = [
    ("queue", {"action": "clear"}),
    ("queue", {"action": "cancel", "prompt_id": "p"}),
    ("list_local_models", {"action": "remove", "name": "model.safetensors"}),
    ("upload_image", {"action": "output", "source_path": "/tmp/x.png"}),
    ("get_image", {"action": "convert", "filename": "a.png"}),
    ("enqueue_workflow", {"action": "rerun", "prompt_id": "p"}),
]
UNREGISTERED_CALLS = [
    ("restart_comfyui", {}),
    ("install_custom_node", {"action": "install", "node_pack": "x"}),
    ("download_model", {"action": "download", "url": "http://x"}),
    ("panel_run", {}),
]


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
        HISTORY: lambda _a: reply(history_entry("p1", {"9": ["a.png"]})),
        GET_IMAGE: save,
        UPLOAD: lambda _a: reply(uploaded("stored.png")),
        LOGS: lambda _a: reply("a line"),
        STRIP: lambda _a: stripped("notes", {"1": {"class_type": "X", "inputs": {}}}),
    }


def exercise_every_operation(client: ComfyClient, tmp_path: Path) -> None:
    ref = tmp_path / "ref.png"
    ref.write_bytes(b"x")
    client.check_reachable()
    client.installed_models()
    client.raw_node_info("KSampler")
    prompt_id = client.submit({"1": {"class_type": "X", "inputs": {}}})
    client.await_completion(prompt_id, poll_s=0)
    [output] = client.run_outputs(prompt_id)
    client.fetch_output(output, tmp_path / "out")
    client.upload_reference(ref, "stored.png")
    client.logs()
    client.strip_workflow({"nodes": []})


def launch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Launch:
    return launch_under_restriction(monkeypatch, run_scripts(tmp_path))


# The server process the facade launches


def test_the_server_is_launched_with_the_tools_and_pairs_the_facade_uses_and_no_preset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started = launch(monkeypatch, tmp_path)

    with ComfyClient.connect(URL) as client:
        client.check_reachable()

    env = started.params.env
    assert started.params.command == "npx" and "comfyui-mcp@0.52.208" in started.params.args
    assert env["COMFYUI_URL"] == URL
    assert set(env["COMFYUI_MCP_TOOL_ALLOW"].split(",")) == EXPECTED_TOOLS
    assert set(env["COMFYUI_MCP_TOOL_ACTION_ALLOW"].split(",")) == EXPECTED_PAIRS
    assert not [name for name in env if name.startswith("COMFYUI_MCP_") and "PRESET" in name]
    assert "--compact" not in started.params.args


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


@pytest.mark.parametrize(("tool", "arguments"), WITHHELD_CALLS)
def test_an_action_outside_the_set_is_withheld_when_the_facade_is_made_to_attempt_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tool: str, arguments: dict[str, Any]
) -> None:
    started = launch(monkeypatch, tmp_path)

    with ComfyClient.connect(URL) as client, pytest.raises(ComfyOptError) as raised:
        client._locked_call(tool, arguments)  # a defect: the choke point every operation uses

    assert raised.value.code == "comfy_action_withheld"
    assert started.server is not None and started.server.inner.calls == []
    assert started.server.refused == [(tool, arguments)]


@pytest.mark.parametrize(("tool", "arguments"), UNREGISTERED_CALLS)
def test_a_tool_outside_the_set_is_never_registered_on_the_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tool: str, arguments: dict[str, Any]
) -> None:
    started = launch(monkeypatch, tmp_path)

    with ComfyClient.connect(URL) as client, pytest.raises(ComfyOptError):
        client._locked_call(tool, arguments)

    assert started.server is not None and started.server.inner.calls == []


def test_a_withheld_action_inside_a_run_is_a_fault_of_the_facade_not_an_unreachable_comfyui(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    launch(monkeypatch, tmp_path)

    with ComfyClient.connect(URL) as client, pytest.raises(ComfyOptError) as raised:
        client._locked_call("queue", {"action": "clear"})

    assert raised.value.code != "comfy_unreachable"


def test_the_withheld_code_belongs_to_the_closed_error_set() -> None:
    from comfy_opt.core.errors import ERROR_CODES

    assert "comfy_action_withheld" in ERROR_CODES


# The skills an agent may use, against the facade's operations


PUBLIC_OPERATIONS = {
    "node_catalog": "read",
    "raw_node_info": "read",
    "submit": "queue",
    "await_completion": "read",
    "run_outputs": "read",
    "fetch_output": "write",
    "upload_reference": "write",
    "logs": "read",
    "strip_workflow": "read",
    "installed_models": "read",
    "check_reachable": "read",
}


def test_every_public_facade_operation_is_classified_by_what_it_does_to_the_machine() -> None:
    from comfy_opt.comfy_client import OPERATIONS

    public = {
        name
        for name, member in inspect.getmembers(ComfyClient, inspect.isfunction)
        if not name.startswith("_") and name not in {"connect", "close"}
    }

    assert {op.method for op in OPERATIONS} == public
    assert {op.method: op.effect for op in OPERATIONS} == PUBLIC_OPERATIONS


def test_the_classified_operations_name_exactly_the_pairs_the_server_is_launched_with() -> None:
    from comfy_opt.comfy_client import OPERATIONS

    assert {f"{op.tool}:{op.action}" for op in OPERATIONS} == EXPECTED_PAIRS


def test_the_agent_skill_registry_wraps_only_read_operations() -> None:
    from comfy_opt.agent_skills import AGENT_SKILLS, skill_violations

    from comfy_opt.comfy_client import OPERATIONS

    assert skill_violations(AGENT_SKILLS, OPERATIONS) == []


@pytest.mark.parametrize("operation", ["submit", "fetch_output", "upload_reference"])
def test_a_skill_wrapping_an_operation_that_queues_or_writes_is_a_violation(
    operation: str,
) -> None:
    from comfy_opt.agent_skills import AgentSkill, skill_violations

    from comfy_opt.comfy_client import OPERATIONS

    skill = AgentSkill(name="looks-harmless", operations=("logs", operation))

    [violation] = skill_violations([skill], OPERATIONS)

    assert "looks-harmless" in violation and operation in violation


def test_a_skill_wrapping_an_operation_the_facade_does_not_have_is_a_violation() -> None:
    from comfy_opt.agent_skills import AgentSkill, skill_violations

    from comfy_opt.comfy_client import OPERATIONS

    [violation] = skill_violations([AgentSkill("odd", ("restart",))], OPERATIONS)

    assert "odd" in violation and "restart" in violation


def test_a_skill_wrapping_read_operations_passes() -> None:
    from comfy_opt.agent_skills import AgentSkill, skill_violations

    from comfy_opt.comfy_client import OPERATIONS

    assert skill_violations([AgentSkill("reader", ("logs", "installed_models"))], OPERATIONS) == []
