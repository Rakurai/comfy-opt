from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from comfy_opt.core.catalog import NodeCatalog

type ApiWorkflow = dict[str, dict[str, Any]]


def required_node_types(ui: Mapping[str, Any]) -> frozenset[str]:
    """Class types the catalog must define: those of nodes that survive into the template.

    Muted and bypassed nodes, reroutes, primitives and note nodes do not survive.
    Raises on API-format or malformed input and on subgraph or group-node constructs, so the
    caller learns of those before it contacts ComfyUI.
    """
    raise NotImplementedError


def ui_to_api(ui: Mapping[str, Any], catalog: NodeCatalog) -> ApiWorkflow:
    """Convert a UI-format workflow to the API format ComfyUI's `/prompt` accepts."""
    raise NotImplementedError
