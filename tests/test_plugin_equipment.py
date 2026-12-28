"""Equip-agents slice 3, R3, R5 and R6: the equipment `describe` declares for each role.

Each role's allow list is written out here as the assignment needs it.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from tests.support.plugin import make_plugin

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


@pytest.mark.parametrize("role", ["proposer", "evaluator", "observer"])
def test_the_other_roles_have_no_server_connection(role: str) -> None:
    assert make_plugin().describe().equipment[role].connections == []


@pytest.mark.parametrize("role", SERVER_ROLES)
def test_the_server_cannot_install_its_panel_or_update_itself(role: str) -> None:
    """Either would replace the pinned release or change the ComfyUI install."""
    env = _env(role)

    assert env["COMFYUI_MCP_PANEL_AUTOINSTALL"] == "0"
    assert env["COMFYUI_MCP_AUTOUPDATE"] == "0"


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


# Each case is a URL and the parts of it that must appear nowhere in the refusal. The last two
# cannot be parsed; a parsing error must not carry the credential either.
REFUSED_URLS = [
    (
        "http://operator:hunter2-secret@render-box:9000",
        ["hunter2-secret", "operator", "render-box"],
    ),
    ("http://operator@render-box:9000", ["operator", "render-box"]),
    ("http://:hunter2-secret@render-box:9000", ["hunter2-secret", "render-box"]),
    (
        "https://operator:hunter2-secret@render-box:9000/api?x=1",
        ["hunter2-secret", "operator", "render-box"],
    ),
    ("http://u:p@[::1/x", ["u:p", "p@"]),
    ("http://hunter2-user:hunter2-secret@[host", ["hunter2-user", "hunter2-secret"]),
]


@pytest.mark.parametrize(("url", "parts"), REFUSED_URLS)
def test_the_refusal_repeats_neither_the_url_nor_its_parts_anywhere(
    url: str,
    parts: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("COMFYUI_URL", url)

    with caplog.at_level(logging.DEBUG), pytest.raises(ComfyOptError) as refused:
        make_plugin().describe()

    error = refused.value
    assert "COMFYUI_URL" in error.message
    surfaces = [str(error), repr(error), error.message, str(error.to_wire()), caplog.text]
    for surface in surfaces:
        for part in [url, *parts]:
            assert part not in surface, (part, surface)
