"""Reading a target's `template.json`."""

from __future__ import annotations

import json
from pathlib import Path

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import ApiWorkflow

TEMPLATE_FILE = "template.json"
SURFACES_DIR = "surfaces"


def invalid_template(message: str, file: str = TEMPLATE_FILE) -> ComfyOptError:
    return ComfyOptError("invalid_template", f"{file}: {message}", {"file": file})


def read_template(target: Path) -> ApiWorkflow:
    """The API-format graph in `target/template.json`; every node needs an inputs mapping."""
    try:
        document = json.loads((target / TEMPLATE_FILE).read_bytes())
    except OSError:
        raise invalid_template("cannot be read") from None
    except ValueError:
        raise invalid_template("is not valid json") from None
    if not isinstance(document, dict):
        raise invalid_template("must be a json object")
    for node_id, node in document.items():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            raise invalid_template(f"node {node_id!r} has no inputs mapping")
    graph: ApiWorkflow = document
    return graph
