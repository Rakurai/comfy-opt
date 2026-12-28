"""Equip-agents slice 3, R3, R5 and R6: the equipment `describe` declares for each role.

The pinned server's tool surface (`SURFACE`) comes from `fixtures/comfyui_mcp/surface-1.3.0.json`,
read from the published package's source, not from the plugin's own constants. Each role's allow
list is written out here as the assignment needs it; `test_plugin_server_smoke.py` checks the
server honours it.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from tests.support.plugin import SURFACE, make_plugin

ROLES = ["proposer", "builder", "evaluator", "executor", "observer"]
SERVER_ROLES = ["builder", "executor"]
SKILL_PAIRS = {"list_packs:skill_list", "list_packs:skill_read"}
SHARED_PAIRS = {
    "create_workflow:node_info",
    "create_workflow:validate",
    "get_workflow:strip",
    "list_local_models:list",
    "upload_image:image",
    "queue:status",
    "queue:list",
    "get_history:list",
    "get_image:get",
    "get_system_stats:stats",
} | SKILL_PAIRS
ALLOWED_PAIRS = {
    "builder": SHARED_PAIRS | {"create_workflow:modify"},
    "executor": SHARED_PAIRS | {"enqueue_workflow:enqueue", "queue:cancel"},
}


def _connection(role: str) -> Any:
    connections = make_plugin().describe().equipment[role].connections
    assert len(connections) == 1
    return connections[0]


def _env(role: str) -> dict[str, str]:
    env = _connection(role).settings["env"]
    assert isinstance(env, dict)
    return env


def _names(value: str) -> list[str]:
    return [item.strip() for item in value.split(",")]


def _pairs(role: str) -> set[str]:
    return set(_names(_env(role)["COMFYUI_MCP_TOOL_ACTION_ALLOW"]))


def _tools(role: str) -> set[str]:
    return set(_names(_env(role)["COMFYUI_MCP_TOOL_ALLOW"]))


def test_every_role_has_equipment() -> None:
    assert set(make_plugin().describe().equipment) == set(ROLES)


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_builder_and_executor_connect_to_the_comfyui_server_pinned_to_a_release(
    role: str,
) -> None:
    connection = _connection(role)

    assert connection.server == "comfyui"
    assert connection.reference == "comfyui-mcp@1.3.0"


@pytest.mark.parametrize("role", ["proposer", "evaluator", "observer"])
def test_the_other_roles_have_no_server_connection(role: str) -> None:
    assert make_plugin().describe().equipment[role].connections == []


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_settings_are_a_complete_mcp_server_configuration_for_the_pinned_release(
    role: str,
) -> None:
    """Optimus passes `settings` through unchanged, so it must start the server by itself."""
    settings = _connection(role).settings

    assert set(settings) == {"command", "args", "env"}
    assert settings["command"] == "npx"
    assert settings["args"] == ["-y", _connection(role).reference]


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_server_cannot_install_its_panel_or_update_itself(role: str) -> None:
    """Either would replace the pinned release or change the ComfyUI install."""
    env = _env(role)

    assert env["COMFYUI_MCP_PANEL_AUTOINSTALL"] == "0"
    assert env["COMFYUI_MCP_AUTOUPDATE"] == "0"


def test_the_two_connections_differ_only_in_what_each_role_may_do() -> None:
    allow = {"COMFYUI_MCP_TOOL_ALLOW", "COMFYUI_MCP_TOOL_ACTION_ALLOW"}
    builder, executor = _connection("builder").settings, _connection("executor").settings

    assert {k: v for k, v in _env("builder").items() if k not in allow} == {
        k: v for k, v in _env("executor").items() if k not in allow
    }
    assert builder["command"] == executor["command"]
    assert builder["args"] == executor["args"]
    assert _pairs("builder") != _pairs("executor")


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_comfyui_url_defaults_to_the_local_instance(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("COMFYUI_URL", raising=False)

    assert _env(role)["COMFYUI_URL"] == "http://localhost:8188"


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_comfyui_url_is_read_from_the_process_environment(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_URL", "http://render-box:9000")

    assert _env(role)["COMFYUI_URL"] == "http://render-box:9000"


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_connection_forwards_no_credential_from_the_process_environment(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_API_KEY", "key-should-not-travel")
    monkeypatch.setenv("CIVITAI_API_TOKEN", "token-should-not-travel")

    description = make_plugin().describe().model_dump_json()

    assert "should-not-travel" not in description
    assert "COMFYUI_API_KEY" not in _env(role)


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_each_role_is_bounded_to_the_actions_its_assignment_needs(role: str) -> None:
    assert _pairs(role) == ALLOWED_PAIRS[role]
    assert _tools(role) == {pair.split(":")[0] for pair in ALLOWED_PAIRS[role]}


def test_the_builder_can_not_enqueue_or_cancel() -> None:
    assert "enqueue_workflow" not in _tools("builder")
    assert "enqueue_workflow:enqueue" not in _pairs("builder")
    assert "queue:cancel" not in _pairs("builder")


def test_the_executor_can_not_modify_a_workflow() -> None:
    assert "create_workflow:modify" not in _pairs("executor")


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_both_roles_may_list_and_read_the_servers_skills_and_nothing_else_of_list_packs(
    role: str,
) -> None:
    assert {p for p in _pairs(role) if p.startswith("list_packs:")} == SKILL_PAIRS


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_every_allowed_tool_and_action_exists_in_the_pinned_server(role: str) -> None:
    """A misspelled pair is a server that refuses to start or a capability silently withheld."""
    for pair in _pairs(role):
        tool, action = pair.split(":")
        assert action in SURFACE["actions"][tool], pair
    for tool in _tools(role):
        assert tool in SURFACE["actions"], tool


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_restriction_names_exact_values_the_server_accepts(role: str) -> None:
    """The pinned server refuses to start on a wildcard, an empty value or an unknown preset;
    a preset would also withhold the tools the roles need."""
    env = _env(role)

    assert "COMFYUI_MCP_TOOL_PRESET" not in env
    for name in ("COMFYUI_MCP_TOOL_ALLOW", "COMFYUI_MCP_TOOL_ACTION_ALLOW"):
        items = _names(env[name])
        assert all(items) and not any("*" in item for item in items)


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_unequipped_operations_stay_withheld(role: str) -> None:
    assert _tools(role).isdisjoint(SURFACE["never_equipped_tools"])
    assert _pairs(role).isdisjoint(SURFACE["never_equipped_actions"])


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_every_tool_with_actions_is_bounded_by_an_action_rule(role: str) -> None:
    """The action rule governs only calls that carry an action, so each allowed tool must list
    at least one pair; a tool left out of the action list is unusable, not unrestricted."""
    assert {pair.split(":")[0] for pair in _pairs(role)} == _tools(role)


@pytest.mark.parametrize("role", ROLES)
def test_no_role_is_equipped_with_a_skill_directory(role: str) -> None:
    """Skills are read through the server, so they always match the pinned release."""
    assert make_plugin().describe().equipment[role].skills == []


CREDENTIAL_URLS = [
    "http://operator:hunter2-secret@render-box:9000",
    "http://operator@render-box:9000",
    "http://:hunter2-secret@render-box:9000",
    "https://operator:hunter2-secret@render-box:9000/api?x=1",
]
SECRET_PARTS = ["hunter2-secret", "operator", "render-box"]


def _refusal(url: str, monkeypatch: pytest.MonkeyPatch) -> ComfyOptError:
    monkeypatch.setenv("COMFYUI_URL", url)
    with pytest.raises(ComfyOptError) as refused:
        make_plugin().describe()
    return refused.value


@pytest.mark.parametrize("url", CREDENTIAL_URLS)
def test_describe_refuses_a_comfyui_url_that_carries_credentials(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Optimus records connection settings, so a credential in the URL would be recorded in the
    clear. The plugin refuses; it does not strip, which would send requests the operator did not
    intend to be unauthenticated. The refusal is a `ComfyOptError`, as for other failures the
    plugin reports with a code, and it reaches the caller of `describe` by being raised."""
    error = _refusal(url, monkeypatch)

    assert error.code == "comfyui_url_has_credentials"
    assert "COMFYUI_URL" in error.message
    assert "remove" in error.message.lower()
    assert "credential" in error.message.lower()


@pytest.mark.parametrize("url", CREDENTIAL_URLS)
def test_the_refusal_repeats_neither_the_url_nor_its_parts_anywhere(
    url: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        error = _refusal(url, monkeypatch)

    surfaces = [str(error), repr(error), error.message, str(error.to_wire()), caplog.text]
    for surface in surfaces:
        for part in [url, *SECRET_PARTS]:
            assert part not in surface, (part, surface)


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_a_comfyui_url_without_userinfo_is_still_passed_through(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_URL", "https://render-box.example:9000/base?x=a@b")

    assert _env(role)["COMFYUI_URL"] == "https://render-box.example:9000/base?x=a@b"


def test_guidance_builds_no_connection_so_a_credential_url_does_not_refuse_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from clo.models.plugin import GuidanceContext

    monkeypatch.setenv("COMFYUI_URL", CREDENTIAL_URLS[0])
    context = GuidanceContext(project_dir=tmp_path, settings={}, operation="change")

    assert make_plugin().guidance("builder", context).strip()


UNPARSEABLE_URLS = [
    "http://u:p@[::1/x",
    "http://u:p@[host",
    "http://[::1/x",
    "http://[host",
]
UNPARSEABLE_SECRET_PARTS = ["u:p", "::1", "host", "[", "p@"]


@pytest.mark.parametrize("url", UNPARSEABLE_URLS)
def test_describe_refuses_a_comfyui_url_that_cannot_be_parsed(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = _refusal(url, monkeypatch)

    assert error.code == "comfyui_url_unparseable"
    assert "COMFYUI_URL" in error.message
    assert error.details == {"variable": "COMFYUI_URL"}
    assert error.__cause__ is None
    assert error.__context__ is None


@pytest.mark.parametrize("url", UNPARSEABLE_URLS)
def test_the_unparseable_refusal_repeats_nothing_of_the_value_anywhere(
    url: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        error = _refusal(url, monkeypatch)

    surfaces = [str(error), repr(error), error.message, str(error.to_wire()), caplog.text]
    for surface in surfaces:
        for part in [url, *UNPARSEABLE_SECRET_PARTS]:
            assert part not in surface, (part, surface)


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_a_bracketed_ipv6_comfyui_url_is_still_passed_through(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_URL", "http://[::1]:8188")

    assert _env(role)["COMFYUI_URL"] == "http://[::1]:8188"
