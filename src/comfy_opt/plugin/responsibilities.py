"""What each role is equipped with, and the gap each item fills.

Every connection or guidance section a role receives is one record. `describe` derives
equipment from these records, so an item cannot be declared without naming what the agent
runtime, Optimus or the upstream tools leave undone.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any, Literal, get_args
from urllib.parse import urlsplit

from clo.models.plugin import Equipment, Role, ToolConnection
from pydantic import BaseModel, ConfigDict, field_validator

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.policy import FreezeEntry

Kind = Literal["connection", "guidance"]
Provider = Literal["optimus", "agent_runtime", "upstream_tools"]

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


class Responsibility(BaseModel):
    """One connection or guidance section a role receives, with the gap it fills.

    `provider` names the capability that lacks the item: the agent runtime, Optimus or the
    upstream tools. The item is equipped or written because that capability leaves `gap` undone.
    """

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

# The proposer, evaluator and observer have no connection: no upstream skill serves them. Their
# only gap is guidance on what a ComfyUI result varies with and how to rate it. No role has a
# skill directory; the builder and executor read the server's skills through `list_packs`.
_EQUIPPED: tuple[Responsibility, ...] = (
    Responsibility(
        role="builder",
        kind="connection",
        subject=SERVER,
        provider="agent_runtime",
        gap=(
            "Edits need the live node definitions, installed models and workflow validation; the "
            "agent runtime has no view of the ComfyUI instance."
        ),
    ),
    Responsibility(
        role="executor",
        kind="connection",
        subject=SERVER,
        provider="optimus",
        gap=(
            "Running a workflow means enqueueing it, following the queue and fetching outputs; "
            "Optimus does not execute workflows for an agent."
        ),
    ),
)


def _section(role: Role, subject: str, provider: Provider, gap: str, text: str) -> Responsibility:
    return Responsibility(
        role=role, kind="guidance", subject=subject, provider=provider, gap=gap, text=text
    )


_FROZEN_GAP = (
    "Which inputs are frozen is this project's configuration; neither Optimus's role prompts nor "
    "the upstream skills know it."
)
_FROZEN_TEXT = "Never change an input listed as frozen below; leave its value as it is."

GUIDANCE: tuple[Responsibility, ...] = (
    _section(
        "builder",
        "ui-export-conversion",
        "upstream_tools",
        "The upstream skills describe the UI and API formats but not this project's rule that a "
        "supplied UI export is converted inline, nor what to report from the conversion.",
        "When the project holds a UI export, convert it inline with `get_workflow` action "
        "`strip`. Report the conversion diagnostic by node and input.",
    ),
    _section(
        "builder",
        "edit-and-validate",
        "upstream_tools",
        "The server's own instructions describe the tools, not this project's rule that node "
        "definitions are read before an edit and the graph is validated before it is handed back.",
        "Before you modify the graph with `create_workflow`, read the node definitions with "
        "`node_info`. Validate the graph before you hand it back.",
    ),
    _section(
        "builder",
        "image-upload",
        "upstream_tools",
        "`upload_image` places a file on the server, but nothing tells the agent to upload once, "
        "to avoid name clashes across projects, or to wire the returned name into every loader.",
        "Upload each supplied image once with `upload_image`, under a name that includes the "
        "source filename and is distinct across projects. Write the name the server returns in "
        "every loader that uses the image.",
    ),
    _section(
        "builder",
        "read-served-skills",
        "agent_runtime",
        "The equipment cannot carry skill directories and the agent runtime does not know the "
        "server serves them, so nothing tells the builder that the workflow format and the "
        "model families are documented there.",
        "Before you edit, read the server's skills `comfyui-core` and `model-compatibility`: "
        "list them with `list_packs` action `skill_list`, then read each with `list_packs` "
        "action `skill_read`.",
    ),
    _section("builder", "frozen-inputs", "optimus", _FROZEN_GAP, _FROZEN_TEXT),
    _section(
        "executor",
        "run-samples",
        "upstream_tools",
        "The tools enqueue one graph at a time; the sample count, one graph per sample and the "
        "report of what ran are this project's rules.",
        "Run one graph per sample with `enqueue_workflow`. Report the requested and realized "
        "samples, each sample's settings and output files, and every failure with its cause.",
    ),
    _section(
        "executor",
        "restore-lost-image",
        "upstream_tools",
        "ComfyUI can lose an uploaded image; the tools do not know where this project recorded "
        "the source.",
        "If ComfyUI no longer has a supplied image, upload it again under the same name from its "
        "recorded path. If the source is missing too, fail with the file and the path.",
    ),
    _section(
        "executor",
        "vary-randomness",
        "upstream_tools",
        "Which randomness a sample may vary, and what to do with a locked source shared by two "
        "inputs, are this project's controls and not in the tool descriptions.",
        "Vary only the randomness the controls allow. If a locked source feeds two randomness "
        "inputs, trace it, leave it fixed and report why.",
    ),
    _section(
        "executor",
        "stop-a-job",
        "upstream_tools",
        "The pinned server's `queue` action `cancel` interrupts whatever is running unless it is "
        "given a job.",
        "When you stop a job, name it with its `prompt_id`; without one, cancel interrupts "
        "whatever is running.",
    ),
    _section(
        "executor",
        "read-served-skills",
        "agent_runtime",
        "The equipment cannot carry skill directories and the agent runtime does not know the "
        "server serves them, so nothing tells the executor that the workflow format and the "
        "reading of a failed run are documented there.",
        "Before you run, read the server's skills `comfyui-core` and `troubleshooting`: list "
        "them with `list_packs` action `skill_list`, then read each with `list_packs` action "
        "`skill_read`.",
    ),
    _section(
        "executor",
        "seeds-as-supplied",
        "upstream_tools",
        "The bundled `comfyui-core` skill says enqueueing randomizes seeds; the pinned server "
        "does not (docs/primer-comfyui-mcp.md, \"Seeds\").",
        "`enqueue_workflow` uses the seeds exactly as supplied, whatever the `comfyui-core` "
        "skill says about randomizing them.",
    ),
    _section("executor", "frozen-inputs", "optimus", _FROZEN_GAP, _FROZEN_TEXT),
    _section(
        "proposer",
        "comfyui-context",
        "optimus",
        "Optimus's proposer prompt is domain-neutral; it does not say where a ComfyUI result "
        "varies or what a change depends on.",
        "A result varies with the seed and sampler settings, prompts, model and LoRA choice, and "
        "resolution. Say which of these a change targets, and name any model the change needs "
        "installed.",
    ),
    _section(
        "evaluator",
        "comfyui-context",
        "optimus",
        "Optimus's evaluator prompt is domain-neutral; it does not say how to relate an edit to "
        "the prescription or how samples differ.",
        "Compare the edit actually made with the change prescribed. Allow for variation between "
        "samples of the same workflow, and say so when an answer is missing instead of guessing.",
    ),
    _section(
        "observer",
        "rating-anchors",
        "optimus",
        "Optimus does not define what a rating between 0.00 and 1.00 means for how strongly an "
        "image shows a described feature.",
        "Rate presence on a 0.00 to 1.00 ratio: 0.00 absent, 0.25 weak, 0.50 partial, 0.75 "
        "strong, 1.00 full.",
    ),
)

RESPONSIBILITIES: tuple[Responsibility, ...] = _EQUIPPED + GUIDANCE


def responsibilities_for(role: Role) -> tuple[Responsibility, ...]:
    return tuple(record for record in RESPONSIBILITIES if record.role == role)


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
    """Each role's connections, read from `RESPONSIBILITIES`. No role carries a skill directory."""
    return {
        role: Equipment(
            skills=[],
            connections=[
                ToolConnection(
                    server=r.subject,
                    reference=SERVER_REFERENCE,
                    settings=_connection_settings(role),
                )
                for r in responsibilities_for(role)
                if r.kind == "connection"
            ],
        )
        for role in get_args(Role)
    }


def guidance_text(role: Role, frozen: Sequence[FreezeEntry]) -> str:
    """The role's recorded sections, with the configured frozen inputs listed after theirs."""
    sections = [r.text for r in responsibilities_for(role) if r.kind == "guidance"]
    if frozen and role in ("builder", "executor"):
        listed = "\n".join(f"- node {entry.node_id}, input {entry.key}" for entry in frozen)
        sections.append(f"Frozen inputs:\n{listed}")
    return "\n\n".join(sections)
