"""What each role is equipped with, and the gap each item fills.

Every skill, connection or guidance section a role receives is one record. `describe` derives
equipment from these records, so an item cannot be declared without naming what the agent
runtime, Optimus or the upstream tools leave undone.
"""

from __future__ import annotations

import os
from typing import Literal, get_args

from clo.models.plugin import Equipment, Role, ToolConnection
from pydantic import BaseModel, ConfigDict, field_validator

Kind = Literal["skill", "connection", "guidance"]
Provider = Literal["optimus", "agent_runtime", "upstream_tools"]

SERVER = "comfyui"
SERVER_REFERENCE = "comfyui-mcp@1.3.0"
COMFYUI_URL = "COMFYUI_URL"
DEFAULT_COMFYUI_URL = "http://localhost:8188"

ALLOWED_ACTIONS: tuple[tuple[str, str], ...] = (
    ("create_workflow", "node_info"),
    ("create_workflow", "modify"),
    ("create_workflow", "validate"),
    ("get_workflow", "strip"),
    ("list_local_models", "list"),
    ("upload_image", "image"),
    ("enqueue_workflow", "enqueue"),
    ("queue", "status"),
    ("queue", "list"),
    ("queue", "cancel"),
    ("get_history", "list"),
    ("get_image", "get"),
    ("get_system_stats", "stats"),
)
ALLOWED_TOOLS: tuple[str, ...] = tuple(dict.fromkeys(tool for tool, _ in ALLOWED_ACTIONS))


class Responsibility(BaseModel):
    """One skill, connection or guidance section a role receives, with the gap it fills."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: Role
    kind: Kind
    subject: str
    provider: Provider
    gap: str
    text: str = ""

    @field_validator("subject", "gap")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


KINDS: tuple[str, ...] = get_args(Kind)
PROVIDERS: tuple[str, ...] = get_args(Provider)

_CORE = (
    "Names the workflow format, node types and pipeline patterns; the runtime knows ComfyUI only "
    "in general and would guess input names and wiring."
)

RESPONSIBILITIES: tuple[Responsibility, ...] = (
    Responsibility(
        role="builder",
        kind="connection",
        subject=SERVER,
        provider="upstream_tools",
        gap=(
            "Edits need the live node definitions, installed models and workflow validation; the "
            "agent runtime has no view of the ComfyUI instance."
        ),
    ),
    Responsibility(
        role="builder",
        kind="skill",
        subject="comfy:comfyui-core",
        provider="upstream_tools",
        gap=_CORE,
    ),
    Responsibility(
        role="builder",
        kind="skill",
        subject="comfy:model-compatibility",
        provider="upstream_tools",
        gap=(
            "Which loaders, samplers, resolutions and LoRAs suit each model family; the live "
            "tools list installed models but not what combines with what."
        ),
    ),
    Responsibility(
        role="executor",
        kind="connection",
        subject=SERVER,
        provider="upstream_tools",
        gap=(
            "Running a workflow means enqueueing it, following the queue and fetching outputs; "
            "Optimus does not execute workflows for an agent."
        ),
    ),
    Responsibility(
        role="executor",
        kind="skill",
        subject="comfy:comfyui-core",
        provider="upstream_tools",
        gap=_CORE,
    ),
    Responsibility(
        role="executor",
        kind="skill",
        subject="comfy:troubleshooting",
        provider="upstream_tools",
        gap=(
            "Reading a failed run's error (out of memory, missing nodes, dtype mismatches, black "
            "images) takes ComfyUI knowledge the runtime lacks; the tools report the error "
            "without interpreting it."
        ),
    ),
)


def responsibilities_for(role: Role) -> tuple[Responsibility, ...]:
    return tuple(record for record in RESPONSIBILITIES if record.role == role)


def _connection_settings() -> dict[str, dict[str, str]]:
    return {
        "env": {
            COMFYUI_URL: os.environ.get(COMFYUI_URL, DEFAULT_COMFYUI_URL),
            "COMFYUI_MCP_TOOL_ALLOW": ",".join(ALLOWED_TOOLS),
            "COMFYUI_MCP_TOOL_ACTION_ALLOW": ",".join(
                f"{tool}:{action}" for tool, action in ALLOWED_ACTIONS
            ),
        }
    }


def equipment() -> dict[Role, Equipment]:
    """Each role's skills and connections, read from `RESPONSIBILITIES`."""
    return {
        role: Equipment(
            skills=[r.subject for r in responsibilities_for(role) if r.kind == "skill"],
            connections=[
                ToolConnection(
                    server=r.subject,
                    reference=SERVER_REFERENCE,
                    settings=_connection_settings(),
                )
                for r in responsibilities_for(role)
                if r.kind == "connection"
            ],
        )
        for role in get_args(Role)
    }
