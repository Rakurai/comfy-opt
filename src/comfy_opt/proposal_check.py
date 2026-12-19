"""Objections to a proposed workflow edit, judged against the measured parent.

A proposal is the worktree's `workflow.json`; the parent is the same file at `HEAD`. A frozen
input is compared by value between the two. When the parent has no workflow there is nothing to
compare, so the freeze rule is skipped. Objections name the node and key, never a value, and a
malformed file is reported by name with a fixed sentence. Pure of optimus: the adapter wraps the
messages.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from comfy_opt.core.child_env import git_environment
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.platform_schemas import PlatformPolicy
from comfy_opt.core.project_images import missing_project_images
from comfy_opt.core.workflow_file import WORKFLOW_FILE, parse_workflow, read_workflow
from comfy_opt.core.workflow_format import ApiWorkflow

GUIDANCE = (
    f"The workflow is a ComfyUI graph kept as one file, `{WORKFLOW_FILE}`, in API format: node "
    "IDs map to `{\"class_type\": ..., \"inputs\": {...}}`, and an input is a value or a "
    "connection `[\"<node id>\", <output index>]`. If the file is missing, write the whole "
    "workflow; if it exists, change only what the request needs. Edit only this file: "
    "`goal.yaml` and `clo/policy.yaml` belong to the operator. Inputs frozen by the run's "
    "policy must keep their value, wiring included. An image-loader node's `image` may be the "
    "path of a file in this project, such as `input/photo.png`; the file is uploaded when the "
    "workflow runs. Find the path with Glob and never invent one.\n"
    "Seeds in the workflow are the seeds used: the same seeds render again with every change. "
    "To give a different image, change the seed. Otherwise leave seeds alone, and never change "
    "a seed to improve a score. Each proposal is checked before it is rendered, and an "
    "objection names the node and key to correct."
)

_UNSET = object()
_UNCHECKABLE_PARENT = (
    "The proposal could not be checked because the measured parent could not be read. Submit it "
    "again unchanged."
)
_UNCHECKABLE_POLICY = (
    "The proposal could not be checked because the run's policy for frozen inputs is invalid. "
    "Submit it again unchanged."
)
_UI_FORMAT = (
    f"The proposed {WORKFLOW_FILE} is a UI-format export, not an API-format graph. Replace it "
    "with an API-format graph, or have the operator convert the export with `comfy-opt import`."
)
_SAFE_TEXT = re.compile(r"[A-Za-z0-9_.:'\" ,/-]{1,200}")
_Pair = tuple[str, str]


def proposal_objections(worktree: Path, platform_policy: Mapping[str, Any] | None) -> list[str]:
    """Every objection to the worktree's workflow against its state at `HEAD`, in one list."""
    try:
        frozen = _frozen(platform_policy)
    except ValidationError:
        return [_UNCHECKABLE_POLICY]
    try:
        parent_graph = _parent_workflow(worktree)
    except (ComfyOptError, OSError):
        return [_UNCHECKABLE_PARENT]
    try:
        graph = read_workflow(worktree)
    except ComfyOptError as error:
        return [_UI_FORMAT if error.code == "ui_format_workflow" else _malformed(error)]
    found: list[str] = []
    if parent_graph is not None:
        for node_id, key in frozen:
            if _differs(parent_graph, graph, node_id, key):
                found.append(
                    f"Input {key} of node {node_id} is frozen by the run's policy and its value "
                    "or wiring changed; restore the parent's setting for it."
                )
    for node_id in missing_project_images(worktree, graph):
        found.append(
            f"Input image of node {node_id} names a file under input/ that this project lacks; "
            "use a path found with Glob."
        )
    return found


def _frozen(platform_policy: Mapping[str, Any] | None) -> tuple[_Pair, ...]:
    policy = PlatformPolicy.model_validate(dict(platform_policy or {}))
    return tuple(dict.fromkeys((entry.node_id, entry.key) for entry in policy.tuning.frozen))


def _effective(graph: ApiWorkflow, node_id: str, key: str) -> Any:
    node = graph.get(node_id)
    if node is None or key not in node["inputs"]:
        return _UNSET
    return node["inputs"][key]


def _differs(parent: ApiWorkflow, proposal: ApiWorkflow, node_id: str, key: str) -> bool:
    before = _effective(parent, node_id, key)
    after = _effective(proposal, node_id, key)
    if before is _UNSET or after is _UNSET:
        return before is not after
    return _canonical(before) != _canonical(after)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _parent_workflow(worktree: Path) -> ApiWorkflow | None:
    """The workflow at `HEAD`, or none when that commit holds no workflow."""
    if not _git(worktree, "ls-tree", "--name-only", "HEAD", "--", WORKFLOW_FILE).strip():
        return None
    return parse_workflow(_git(worktree, "show", f"HEAD:{WORKFLOW_FILE}"))


def _git(worktree: Path, *arguments: str) -> bytes:
    done = subprocess.run(
        ["git", "-C", str(worktree), *arguments],
        capture_output=True,
        check=False,
        env=git_environment(),
    )
    if done.returncode != 0:
        raise ComfyOptError("git_failed", f"git {arguments[0]} failed")
    return done.stdout


def _malformed(error: ComfyOptError) -> str:
    """The feedback for a workflow that cannot be read: the file when it is plain text, and no
    reason, since a reason can quote node IDs or keys the proposal wrote. Content never
    travels."""
    file = (error.details or {}).get("file")
    where = file if isinstance(file, str) and _SAFE_TEXT.fullmatch(file) else "the workflow file"
    return (
        f"The proposed workflow cannot be read: {where} is malformed. "
        "Correct it before resubmitting."
    )
