"""The project's one workflow: `workflow.json` in ComfyUI API format, and its graph helpers."""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import ApiWorkflow

WORKFLOW_FILE = "workflow.json"

IMAGE_OUTPUT_CLASSES = frozenset({"SaveImage"})
"""Class types whose nodes are the expected outputs of an image run."""

UI_FORMAT_MESSAGE = (
    f"{WORKFLOW_FILE}: is a UI-format export; convert it with "
    f"`comfy-opt import UI.json --output {WORKFLOW_FILE}`"
)


def invalid_workflow(message: str) -> ComfyOptError:
    return ComfyOptError(
        "invalid_workflow", f"{WORKFLOW_FILE}: {message}", {"file": WORKFLOW_FILE}
    )


def is_connection(value: Any) -> bool:
    """A connection is `[node_id, slot_index]`: a string then an integer that is not a bool."""
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], str)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def parse_workflow(content: bytes) -> ApiWorkflow:
    """The API-format graph in `content`; every node needs an inputs mapping. A UI-format
    export raises `ui_format_workflow`."""
    try:
        document = json.loads(content)
    except json.JSONDecodeError as error:
        raise invalid_workflow(
            f"is not valid json: {error.msg} at line {error.lineno} column {error.colno}"
        ) from None
    except ValueError:
        raise invalid_workflow("is not valid json") from None
    if not isinstance(document, dict):
        raise invalid_workflow("must be a json object")
    if "nodes" in document and "links" in document:
        raise ComfyOptError("ui_format_workflow", UI_FORMAT_MESSAGE, {"file": WORKFLOW_FILE})
    for node_id, node in document.items():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            raise invalid_workflow(f"node {node_id!r} has no inputs mapping")
    graph: ApiWorkflow = document
    return graph


def read_workflow(project: Path) -> ApiWorkflow:
    """The graph in `project/workflow.json`."""
    try:
        content = (project / WORKFLOW_FILE).read_bytes()
    except OSError:
        raise invalid_workflow("cannot be read") from None
    return parse_workflow(content)


def graph_sha256(graph: Mapping[str, object]) -> str:
    """Hex digest of the graph's canonical JSON (sorted keys, no whitespace)."""
    canonical = json.dumps(graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def expected_outputs(graph: ApiWorkflow) -> tuple[str, ...]:
    """Node IDs of the graph's `IMAGE_OUTPUT_CLASSES` nodes, in the graph's own order."""
    return tuple(
        node_id for node_id, node in graph.items() if node.get("class_type") in IMAGE_OUTPUT_CLASSES
    )


def wire_images(graph: ApiWorkflow, uploaded: Mapping[str, str]) -> ApiWorkflow:
    """A copy of `graph` with each node in `uploaded` (node ID to stored file name) reading that
    file as its `image` input."""
    wired: ApiWorkflow = copy.deepcopy(graph)
    for node_id, stored in uploaded.items():
        wired[node_id]["inputs"]["image"] = stored
    return wired
