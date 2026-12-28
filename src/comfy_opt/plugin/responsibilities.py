"""What each role is equipped with and told about ComfyUI.

The builder and executor connect to the pinned `comfyui-mcp` server, restricted to the tool
actions each needs. Every role may also receive short ComfyUI guidance.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any, get_args
from urllib.parse import urlsplit

from clo.models.plugin import Equipment, Role, ToolConnection

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.policy import FreezeEntry

SERVER = "comfyui"
SERVER_REFERENCE = "comfyui-mcp@1.3.0"
COMFYUI_URL = "COMFYUI_URL"
DEFAULT_COMFYUI_URL = "http://localhost:8188"

# The pairs both server roles may use, with the two that read the server's own skills. The
# builder adds `create_workflow:modify`; the executor adds enqueueing and cancelling.
_SHARED_ACTIONS: tuple[tuple[str, str], ...] = (
    ("create_workflow", "node_info"),
    ("create_workflow", "validate"),
    ("get_workflow", "strip"),
    ("list_local_models", "list"),
    ("upload_image", "image"),
    ("queue", "status"),
    ("queue", "list"),
    ("get_history", "list"),
    ("get_image", "get"),
    ("get_system_stats", "stats"),
    ("list_packs", "skill_list"),
    ("list_packs", "skill_read"),
)
ALLOWED_ACTIONS: dict[Role, tuple[tuple[str, str], ...]] = {
    "builder": (*_SHARED_ACTIONS, ("create_workflow", "modify")),
    "executor": (*_SHARED_ACTIONS, ("enqueue_workflow", "enqueue"), ("queue", "cancel")),
}

_SERVER_ROLES: tuple[Role, ...] = ("builder", "executor")

_FROZEN = "Never change an input listed as frozen below; leave its value as it is."

_GUIDANCE: dict[Role, tuple[str, ...]] = {
    "builder": (
        "Write the API-format graph to `workflow.json`, including a `SaveImage` node. Read the "
        "definition of each node with `create_workflow` action `node_info` before you use it, "
        "choose models from `list_local_models`, and use `create_workflow` actions `modify` "
        "and `validate` to edit and validate the graph.",
        "For a supplied `ui_export`, pass its graph inline to `get_workflow` with action "
        "`strip` and format `api`. Report conversion warnings by node and input.",
        "Upload each supplied image the workflow needs once with `upload_image`, under a name "
        "that includes the source filename and is distinct across projects. Write the name the "
        "server returns in every loader that uses the image.",
        "Before you edit, read the server's skills `comfyui-core` and `model-compatibility` with "
        "`list_packs` actions `skill_list` and `skill_read`.",
        _FROZEN,
    ),
    "executor": (
        "Run `count` samples starting at `first_sample_index`. Submit one graph per sample "
        "with `enqueue_workflow`. For each index above 1, vary unfrozen seeds and "
        "keep other inputs fixed. When you stop a job, pass its `prompt_id`, or cancel "
        "interrupts whatever is running.",
        "Retrieve each sample's output files with `get_image` into the output directory you were "
        "assigned via `save_dir`.",
        "Report each sample with `mcp__optimus__report_sample` as soon as it finishes. Send "
        "`index` (the assigned 1-based index), `files` (paths relative to the output directory), "
        "`settings` (an object that includes the actual seeds) and, on failure, `error`. Set "
        "`responsibility` to `candidate` or `infrastructure` for a failure. Set `limitation` to "
        "`single_realization` when the workflow can produce only one realization; it can be "
        "sent alone. Report each sample once. Send no final report.",
        "Before you run, read the server's skills `comfyui-core` and `troubleshooting` with "
        "`list_packs` actions `skill_list` and `skill_read`. The `comfyui-core` skill says "
        "enqueueing randomizes seeds; the pinned server does not.",
        _FROZEN,
    ),
    "proposer": (
        "A result varies with the seed and sampler settings, prompts, model and LoRA choice, and "
        "resolution. Say which of these a change targets, and name any model the change needs "
        "installed.",
    ),
    "evaluator": (
        "Compare the edit actually made with the change prescribed. Allow for variation between "
        "samples of the same workflow, and say so when an answer is missing instead of guessing.",
    ),
    "observer": (
        "Rate presence on a 0.00 to 1.00 ratio: 0.00 absent, 0.25 weak, 0.50 partial, 0.75 "
        "strong, 1.00 full.",
    ),
}


def _comfyui_url() -> str:
    """Return the configured ComfyUI URL, refusing one that carries credentials or cannot be parsed.

    Optimus records connection settings, so userinfo in the URL would be recorded in the clear.
    The error names the variable only and is built outside any ``except`` block, so neither
    the URL nor a parse error is chained into it.
    """
    url = os.environ.get(COMFYUI_URL, DEFAULT_COMFYUI_URL)
    unparseable = False
    has_credentials = False
    try:
        parts = urlsplit(url)
        has_credentials = parts.username is not None or parts.password is not None
    except ValueError:
        unparseable = True
    if unparseable:
        raise ComfyOptError(
            code="comfyui_url_unparseable",
            message=f"{COMFYUI_URL} is not a valid URL; correct it.",
            details={"variable": COMFYUI_URL},
        )
    if has_credentials:
        raise ComfyOptError(
            code="comfyui_url_has_credentials",
            message=(
                f"{COMFYUI_URL} carries credentials in its URL; "
                "remove the user name and password from the URL."
            ),
            details={"variable": COMFYUI_URL},
        )
    return url


def _connection_settings(role: Role) -> dict[str, Any]:
    url = _comfyui_url()
    actions = ALLOWED_ACTIONS[role]
    tools = tuple(dict.fromkeys(tool for tool, _ in actions))
    return {
        "command": "npx",
        "args": ["-y", SERVER_REFERENCE],
        "env": {
            COMFYUI_URL: url,
            "COMFYUI_MCP_PANEL_AUTOINSTALL": "0",
            "COMFYUI_MCP_AUTOUPDATE": "0",
            "COMFYUI_MCP_TOOL_ALLOW": ",".join(tools),
            "COMFYUI_MCP_TOOL_ACTION_ALLOW": ",".join(f"{t}:{a}" for t, a in actions),
        },
    }


def equipment() -> dict[Role, Equipment]:
    """Each role's connections: the builder and executor get the server, no role gets a skill."""
    return {
        role: Equipment(
            skills=[],
            connections=(
                [
                    ToolConnection(
                        server=SERVER,
                        reference=SERVER_REFERENCE,
                        settings=_connection_settings(role),
                    )
                ]
                if role in _SERVER_ROLES
                else []
            ),
        )
        for role in get_args(Role)
    }


def guidance_text(role: Role, frozen: Sequence[FreezeEntry]) -> str:
    """The role's guidance, with the configured frozen inputs listed after it."""
    sections = list(_GUIDANCE.get(role, ()))
    if frozen and role in _SERVER_ROLES:
        listed = "\n".join(f"- node {entry.node_id}, input {entry.key}" for entry in frozen)
        sections.append(f"Frozen inputs:\n{listed}")
    return "\n\n".join(sections)
