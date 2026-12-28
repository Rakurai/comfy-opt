"""The project's one workflow: `workflow.json` in ComfyUI API format, and its graph helpers."""

from __future__ import annotations

import json
from pathlib import Path

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import ApiWorkflow

WORKFLOW_FILE = "workflow.json"

UI_FORMAT_MESSAGE = f"{WORKFLOW_FILE}: is a UI-format export, not an API-format graph"


def invalid_workflow(message: str) -> ComfyOptError:
    return ComfyOptError(
        "invalid_workflow", f"{WORKFLOW_FILE}: {message}", {"file": WORKFLOW_FILE}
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
    except ValueError as error:
        raise invalid_workflow(f"is not valid json: {error}") from error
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
    except OSError as error:
        raise invalid_workflow(error.strerror or str(error)) from error
    return parse_workflow(content)
