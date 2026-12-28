"""Equip-agents slice 2, R1 to R3 and R7: the equipment `describe` declares for each role.

The pinned server's tool surface comes from `fixtures/comfyui_mcp/surface-1.3.0.json`, read from the
published package's source, not from the plugin's own constants.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.support.plugin import make_plugin

SURFACE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures/comfyui_mcp/surface-1.3.0.json").read_text()
)
ROLES = ["proposer", "builder", "evaluator", "executor", "observer"]
ALLOWED_PAIRS = {
    "create_workflow:node_info",
    "create_workflow:modify",
    "create_workflow:validate",
    "get_workflow:strip",
    "list_local_models:list",
    "upload_image:image",
    "enqueue_workflow:enqueue",
    "queue:status",
    "queue:list",
    "queue:cancel",
    "get_history:list",
    "get_image:get",
    "get_system_stats:stats",
}
ALLOWED_TOOLS = {pair.split(":")[0] for pair in ALLOWED_PAIRS}


def _connection(role: str) -> Any:
    connections = make_plugin().describe().equipment[role].connections
    assert len(connections) == 1
    return connections[0]


def _env(role: str = "executor") -> dict[str, str]:
    env = _connection(role).settings["env"]
    assert isinstance(env, dict)
    return env


def _names(value: str) -> list[str]:
    return [item.strip() for item in value.split(",")]


def test_every_role_has_equipment() -> None:
    assert set(make_plugin().describe().equipment) == set(ROLES)


@pytest.mark.parametrize("role", ["builder", "executor"])
def test_the_builder_and_executor_connect_to_the_comfyui_server_pinned_to_a_release(
    role: str,
) -> None:
    connection = _connection(role)

    assert connection.server == "comfyui"
    assert connection.reference == "comfyui-mcp@1.3.0"


@pytest.mark.parametrize("role", ["proposer", "evaluator", "observer"])
def test_the_other_roles_have_no_server_connection(role: str) -> None:
    assert make_plugin().describe().equipment[role].connections == []


def test_both_connections_carry_the_same_environment() -> None:
    assert _connection("builder").settings == _connection("executor").settings


def test_comfyui_url_defaults_to_the_local_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COMFYUI_URL", raising=False)

    assert _env()["COMFYUI_URL"] == "http://localhost:8188"


def test_comfyui_url_is_read_from_the_process_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COMFYUI_URL", "http://render-box:9000")

    assert _env()["COMFYUI_URL"] == "http://render-box:9000"


def test_the_connection_forwards_no_credential_from_the_process_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COMFYUI_API_KEY", "key-should-not-travel")
    monkeypatch.setenv("CIVITAI_API_TOKEN", "token-should-not-travel")

    description = make_plugin().describe().model_dump_json()

    assert "should-not-travel" not in description
    assert "COMFYUI_API_KEY" not in _env()


def test_the_server_bounds_its_tools_to_the_allowed_ones() -> None:
    assert set(_names(_env()["COMFYUI_MCP_TOOL_ALLOW"])) == ALLOWED_TOOLS


def test_the_server_bounds_its_actions_to_the_allowed_pairs() -> None:
    assert set(_names(_env()["COMFYUI_MCP_TOOL_ACTION_ALLOW"])) == ALLOWED_PAIRS


def test_every_allowed_tool_and_action_exists_in_the_pinned_server() -> None:
    """A misspelled pair is a server that refuses to start or a capability silently withheld."""
    for pair in _names(_env()["COMFYUI_MCP_TOOL_ACTION_ALLOW"]):
        tool, action = pair.split(":")
        assert action in SURFACE["actions"][tool], pair
    for tool in _names(_env()["COMFYUI_MCP_TOOL_ALLOW"]):
        assert tool in SURFACE["actions"], tool


def test_the_restriction_names_exact_values_the_server_accepts() -> None:
    """The pinned server refuses to start on a wildcard, an empty value or an unknown preset;
    a preset would also withhold the tools the roles need."""
    env = _env()

    assert "COMFYUI_MCP_TOOL_PRESET" not in env
    for name in ("COMFYUI_MCP_TOOL_ALLOW", "COMFYUI_MCP_TOOL_ACTION_ALLOW"):
        items = _names(env[name])
        assert all(items) and not any("*" in item for item in items)


def test_the_unequipped_operations_stay_withheld() -> None:
    env = _env()
    tools = set(_names(env["COMFYUI_MCP_TOOL_ALLOW"]))
    pairs = set(_names(env["COMFYUI_MCP_TOOL_ACTION_ALLOW"]))

    assert tools.isdisjoint(SURFACE["never_equipped_tools"])
    assert pairs.isdisjoint(SURFACE["never_equipped_actions"])


def test_every_tool_with_actions_is_bounded_by_an_action_rule() -> None:
    """The action rule governs only calls that carry an action, so each allowed tool must list
    at least one pair; a tool left out of the action list is unusable, not unrestricted."""
    pairs = {pair.split(":")[0] for pair in _names(_env()["COMFYUI_MCP_TOOL_ACTION_ALLOW"])}

    assert pairs == set(_names(_env()["COMFYUI_MCP_TOOL_ALLOW"]))


@pytest.mark.parametrize("role", ROLES)
def test_equipped_skills_are_upstream_skills_that_serve_the_equipped_operations(
    role: str,
) -> None:
    skills = make_plugin().describe().equipment[role].skills

    assert len(skills) == len(set(skills))
    for skill in skills:
        plugin, _, name = skill.partition(":")
        assert plugin == "comfy", skill
        assert name in SURFACE["published_skills"], skill
        assert name not in SURFACE["skills_directing_unequipped_work"], skill


@pytest.mark.parametrize("role", ["builder", "executor"])
def test_the_roles_that_use_the_server_get_its_core_skill(role: str) -> None:
    assert "comfy:comfyui-core" in make_plugin().describe().equipment[role].skills
