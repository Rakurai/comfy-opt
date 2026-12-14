from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from comfy_opt.core.catalog import NodeCatalog, NodeSpec
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_resolution import Constant, SourceResolver, survives

type ApiWorkflow = dict[str, dict[str, Any]]

_GROUP_NODE_PREFIX = "workflow>"


def required_node_types(ui: Mapping[str, Any]) -> frozenset[str]:
    """Class types the catalog must define: those of nodes that survive into the template.

    Muted and bypassed nodes, reroutes, primitives and note nodes do not survive.
    Raises on API-format or malformed input and on subgraph or group-node constructs, so the
    caller learns of those before it contacts ComfyUI.
    """
    return frozenset(str(node["type"]) for node in _checked_nodes(ui) if survives(node))


def ui_to_api(ui: Mapping[str, Any], catalog: NodeCatalog) -> ApiWorkflow:
    """Convert a UI-format workflow to the API format ComfyUI's `/prompt` accepts."""
    nodes = _checked_nodes(ui)
    links = _link_table(ui)
    api: ApiWorkflow = {}
    resolver = SourceResolver(nodes, links)
    for node in nodes:
        if not survives(node):
            continue
        node_id, node_type = str(node["id"]), str(node["type"])
        spec = catalog.nodes.get(node_type)
        if spec is None:
            raise ComfyOptError(
                "unknown_node_type",
                f"Node {node_id} has type {node_type!r}, which the node catalog does not define",
                {"node_id": node_id, "node_type": node_type},
            )
        inputs = _widget_inputs(node, node_id, spec)
        inputs.update(_connections(node, resolver))
        api[node_id] = {"class_type": node_type, "inputs": inputs}
    return api


def _checked_nodes(ui: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The UI document's nodes, after format detection and construct checks."""
    _require_ui_format(ui)
    nodes: list[Mapping[str, Any]] = ui["nodes"]
    group_types = _group_node_types(ui)
    subgraph_ids = _subgraph_ids(ui)
    for node in nodes:
        node_type = str(node["type"])
        construct = None
        if node_type.startswith(_GROUP_NODE_PREFIX) or node_type in group_types:
            construct = "group_node"
        elif node_type in subgraph_ids:
            construct = "subgraph"
        if construct is not None:
            node_id = str(node["id"])
            raise ComfyOptError(
                "unsupported_construct",
                f"Node {node_id} ({node_type}) is a {construct.replace('_', ' ')}, "
                "which import does not support",
                {"node_id": node_id, "node_type": node_type, "construct": construct},
            )
    return nodes


def _require_ui_format(ui: Mapping[str, Any]) -> None:
    if "nodes" in ui:
        nodes = ui["nodes"]
        if isinstance(nodes, list) and all(
            isinstance(n, Mapping) and "id" in n and "type" in n for n in nodes
        ):
            return
        raise ComfyOptError(
            "invalid_workflow", "The workflow's `nodes` is not a list of nodes with id and type"
        )
    if ui and all(isinstance(v, Mapping) and "class_type" in v for v in ui.values()):
        raise ComfyOptError(
            "api_format_rejected",
            "The workflow is already in API format; import takes a UI-format workflow "
            "(saved from the ComfyUI editor, not exported as API)",
        )
    raise ComfyOptError(
        "invalid_workflow", "The document is neither a UI-format nor an API-format workflow"
    )


def _group_node_types(ui: Mapping[str, Any]) -> frozenset[str]:
    extra = ui.get("extra")
    group_nodes = extra.get("groupNodes") if isinstance(extra, Mapping) else None
    return frozenset(group_nodes) if isinstance(group_nodes, Mapping) else frozenset()


def _subgraph_ids(ui: Mapping[str, Any]) -> frozenset[str]:
    definitions = ui.get("definitions")
    subgraphs = definitions.get("subgraphs") if isinstance(definitions, Mapping) else None
    if not isinstance(subgraphs, list):
        return frozenset()
    return frozenset(str(s["id"]) for s in subgraphs if isinstance(s, Mapping) and "id" in s)


def _link_table(ui: Mapping[str, Any]) -> dict[int, tuple[str, int]]:
    """Link id to (origin node id, origin slot)."""
    table: dict[int, tuple[str, int]] = {}
    for position, entry in enumerate(ui.get("links") or []):
        try:
            if not isinstance(entry, list) or len(entry) < 3:
                raise ValueError("expected a list of at least link id, origin node and slot")
            link_id, origin, origin_slot = entry[0], entry[1], entry[2]
            table[link_id] = (str(origin), int(origin_slot))
        except (ValueError, TypeError) as error:
            raise ComfyOptError(
                "invalid_workflow",
                f"links entry {position} is malformed: {error}",
                {"links_index": position},
            ) from None
    return table


def _widget_inputs(node: Mapping[str, Any], node_id: str, spec: NodeSpec) -> dict[str, Any]:
    values: list[Any] = list(node.get("widgets_values") or [])
    widgets = [i for i in spec.inputs if i.kind == "widget"]
    expected = sum(2 if i.control_after_generate else 1 for i in widgets)
    if len(values) != expected:
        raise ComfyOptError(
            "widget_mismatch",
            f"Node {node_id} ({spec.class_type}) has {len(values)} widget values "
            f"but the node catalog declares {expected}",
            {
                "node_id": node_id,
                "node_type": spec.class_type,
                "expected": expected,
                "actual": len(values),
            },
        )
    inputs: dict[str, Any] = {}
    position = 0
    for widget in widgets:
        inputs[widget.name] = values[position]
        position += 2 if widget.control_after_generate else 1
    return inputs


def _connections(node: Mapping[str, Any], resolver: SourceResolver) -> dict[str, Any]:
    """Inputs that are connected, which override any widget value of the same name.

    A connection that resolves to a primitive supplies its constant; one that resolves to
    nothing (a muted source) is omitted, and its widget value, if any, is kept.
    """
    connections: dict[str, Any] = {}
    for entry in node.get("inputs") or []:
        source = resolver.input_source(node, entry)
        if isinstance(source, Constant):
            connections[entry["name"]] = source.value
        elif source is not None:
            connections[entry["name"]] = [source[0], source[1]]
    return connections
