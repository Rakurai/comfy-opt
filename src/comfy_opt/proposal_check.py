"""Objections to a proposed workflow edit, judged against the measured parent.

A proposal is the worktree's files; the parent is the same files at `HEAD`. What ComfyUI would
receive for an input is its effective value (goal pin over surface value over template), so a
frozen or upload-supplied input is compared by effective value, whichever file an edit lands in.
Objections name the node and key, never a value, and a malformed file is reported by name with a
fixed sentence. Pure of optimus: the adapter wraps the messages.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from comfy_opt.core.assembler import assemble_with_pins
from comfy_opt.core.bindings import BINDINGS_FILE, Bindings, load_bindings
from comfy_opt.core.child_env import git_environment
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, InputSlot
from comfy_opt.core.platform_schemas import PlatformPolicy
from comfy_opt.core.policy import POLICY_FILE
from comfy_opt.core.template import SURFACES_DIR, TEMPLATE_FILE
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.workflow_inputs import WORKFLOW_INPUTS_FILE, read_declarations

GUIDANCE = (
    "The workflow is a ComfyUI graph kept as files. `template.json` holds the API-format graph: "
    "its nodes, their wiring and their default values. `surfaces/*.yaml` hold per-node value "
    "overrides keyed by node ID, which ComfyUI receives merged over the template. Change values "
    "in the surface files, and edit `template.json` only to add, remove or rewire nodes. A "
    "surface entry may name only a value input the template has, never a connection.\n"
    "Goal pins in `goal.yaml` override both, so an edit to a pinned input has no effect. Inputs "
    "frozen by the run's policy must keep their value, wiring included, and a reference image "
    "bound to an image loader is uploaded in place of that loader's `image` value, so leave it "
    "alone. Each proposal is checked before it is rendered, and an objection names the node and "
    "key to correct."
)

_UNSET = object()
_UNCHECKABLE_PARENT = (
    "The proposal could not be checked because the measured parent could not be read. Submit it "
    "again unchanged."
)
UNCHECKABLE_POLICY = (
    "The proposal could not be checked because the run's policy for frozen inputs is invalid. "
    "Submit it again unchanged."
)
_SAFE_TEXT = re.compile(r"[A-Za-z0-9_.:'\" ,/-]{1,200}")
_WORKFLOW_FILES = (TEMPLATE_FILE, GOAL_FILE, WORKFLOW_INPUTS_FILE, BINDINGS_FILE, POLICY_FILE)
_Pair = tuple[str, str]


def proposal_objections(worktree: Path, platform_policy: Mapping[str, Any] | None) -> list[str]:
    """Every objection to the worktree's files against their state at `HEAD`, in one list."""
    try:
        frozen = frozen_inputs(platform_policy)
    except ValidationError:
        return [UNCHECKABLE_POLICY]
    try:
        with tempfile.TemporaryDirectory(prefix="comfy-opt-parent-") as scratch:
            parent_dir = Path(scratch)
            export_parent(worktree, parent_dir)
            parent_graph, bound = _assembled(parent_dir)
    except (ComfyOptError, OSError):
        return [_UNCHECKABLE_PARENT]
    try:
        graph, proposed_bound = _assembled(worktree)
        bound |= proposed_bound
    except ComfyOptError as error:
        return [malformed_workflow(error)]
    return graph_objections(parent_graph, graph, frozen=frozen, bound=bound)


def graph_objections(
    parent_graph: ApiWorkflow,
    graph: ApiWorkflow,
    *,
    frozen: Collection[_Pair],
    bound: Collection[str],
) -> list[str]:
    """Objections to `graph`'s effective values against `parent_graph`: frozen inputs that
    changed and `image` inputs of nodes a binding feeds."""
    found: list[str] = []
    frozen_keys = set(frozen)
    for node_id, key in frozen:
        if _differs(parent_graph, graph, node_id, key):
            found.append(
                f"Input {key} of node {node_id} is frozen by the run's policy and its value or "
                "wiring changed; restore the parent's setting for it."
            )
    for node_id in sorted(bound):
        image_edited = _differs(parent_graph, graph, node_id, "image")
        if (node_id, "image") not in frozen_keys and image_edited:
            found.append(
                f"Input image of node {node_id} is supplied by its bound reference upload, so "
                "an edit would be overwritten; restore the parent's setting and keep the binding."
            )
    return found


def frozen_inputs(platform_policy: Mapping[str, Any] | None) -> tuple[_Pair, ...]:
    policy = PlatformPolicy.model_validate(dict(platform_policy or {}))
    return tuple(dict.fromkeys((entry.node_id, entry.key) for entry in policy.tuning.frozen))


def bound_nodes(slots: Iterable[InputSlot], bindings: Bindings) -> set[str]:
    """Nodes of the declared input `slots` that a binding feeds."""
    bound = {entry.slot for entry in bindings.entries}
    return {slot.node_id for slot in slots if slot.name in bound}


def _assembled(directory: Path) -> tuple[ApiWorkflow, set[str]]:
    """The graph with the declared pins applied and the nodes a binding feeds, from the one
    reading of the directory's declarations."""
    declared = read_declarations(directory)
    graph = assemble_with_pins(directory, declared.pins)
    return graph, bound_nodes(declared.slots, load_bindings(directory))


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
    return canonical(before) != canonical(after)


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def head_revision(worktree: Path) -> str:
    return _git(worktree, "rev-parse", "HEAD").decode().strip()


def committed_bytes(worktree: Path, name: str) -> bytes:
    """The content of `name` at `HEAD`; `git_failed` when `HEAD` has no such file."""
    return _git(worktree, "show", f"HEAD:{name}")


def committed_path_known(worktree: Path, name: str) -> bool | None:
    """Whether `HEAD` holds `name`; `None` when Git cannot say."""
    try:
        return bool(_git(worktree, "ls-tree", "-z", "HEAD", "--", name))
    except ComfyOptError:
        return None


def export_parent(worktree: Path, destination: Path) -> None:
    """Write the workflow and policy files of `HEAD` under `destination`, surfaces included."""
    listing = _git(worktree, "ls-tree", "-r", "--name-only", "-z", "HEAD")
    for name in listing.decode("utf-8", "replace").split("\0"):
        in_surfaces = name.startswith(f"{SURFACES_DIR}/") and name.endswith(".yaml")
        if name in _WORKFLOW_FILES or in_surfaces:
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(committed_bytes(worktree, name))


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


def malformed_workflow(error: ComfyOptError) -> str:
    """The feedback for a workflow that no longer assembles: the file when it is plain text, and
    no reason, since a reason can quote node IDs or keys the proposal wrote. Content never
    travels."""
    file = (error.details or {}).get("file")
    where = file if isinstance(file, str) and _SAFE_TEXT.fullmatch(file) else "the workflow files"
    return (
        f"The proposed workflow cannot be assembled: {where} is malformed. "
        "Correct it before resubmitting."
    )
