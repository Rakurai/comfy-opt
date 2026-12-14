"""Resolution of the UI nodes that never reach the API template.

Muted, bypassed, reroute, primitive and note nodes are frontend constructs. A connection
into one of them is followed back to a node that survives, or to a constant value.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from comfy_opt.core.errors import ComfyOptError

MODE_MUTED = 2
MODE_BYPASSED = 4

_REROUTE = "Reroute"
_PRIMITIVE = "PrimitiveNode"
_NOTE_TYPES = frozenset({"Note", "MarkdownNote"})


@dataclass(frozen=True)
class Constant:
    """A value a primitive node supplies in place of a connection."""

    value: Any


type Source = tuple[str, int] | Constant | None
"""Where an input's value comes from: (node id, output slot), a constant, or nothing."""

type LinkTable = Mapping[int, tuple[str, int]]


def survives(node: Mapping[str, Any]) -> bool:
    """Whether the node becomes a node of the API template."""
    return not (
        node.get("mode") in (MODE_MUTED, MODE_BYPASSED)
        or node["type"] == _REROUTE
        or node["type"] == _PRIMITIVE
        or node["type"] in _NOTE_TYPES
    )


class SourceResolver:
    """Follows connections through dropped nodes to what actually supplies the value."""

    def __init__(self, nodes: list[Mapping[str, Any]], links: LinkTable) -> None:
        self._nodes = {str(n["id"]): n for n in nodes}
        self._links = links

    def input_source(self, node: Mapping[str, Any], entry: Mapping[str, Any]) -> Source:
        """The source of one input slot of `node`, or None when it is not connected."""
        link_id = entry.get("link")
        if link_id is None:
            return None
        origin, slot = self._origin(link_id)
        return self._resolve(origin, slot, ())

    def _origin(self, link_id: Any) -> tuple[str, int]:
        try:
            return self._links[link_id]
        except (KeyError, TypeError):
            raise ComfyOptError(
                "invalid_workflow",
                f"An input names link {link_id!r}, which the workflow's links table does not hold",
                {"link_id": link_id},
            ) from None

    def _resolve(self, node_id: str, slot: int, path: tuple[str, ...]) -> Source:
        node = self._nodes.get(node_id)
        if node is None or survives(node):
            return (node_id, slot)
        if node_id in path:
            raise ComfyOptError(
                "invalid_workflow",
                f"Nodes {', '.join(path)} form a cycle through muted, bypassed or reroute nodes",
                {"node_id": node_id},
            )
        path = (*path, node_id)
        mode = node.get("mode")
        if mode == MODE_MUTED:
            return None
        if mode == MODE_BYPASSED:
            return self._through_bypass(node, node_id, slot, path)
        if node["type"] == _PRIMITIVE:
            values = node.get("widgets_values") or []
            return Constant(values[0]) if values else None
        if node["type"] == _REROUTE:
            return self._first_linked_input(node, None, path)
        return None  # a note has no outputs

    def _through_bypass(
        self, node: Mapping[str, Any], node_id: str, slot: int, path: tuple[str, ...]
    ) -> Source:
        outputs = node.get("outputs") or []
        output_type = outputs[slot].get("type") if slot < len(outputs) else None
        source = self._first_linked_input(node, output_type, path)
        if source is None and not self._has_linked_input(node, output_type):
            raise ComfyOptError(
                "unresolvable_bypass",
                f"Bypassed node {node_id} ({node['type']}) has no connected input of type "
                f"{output_type!r} to forward to its output {slot}",
                {"node_id": node_id, "node_type": str(node["type"])},
            )
        return source

    @staticmethod
    def _has_linked_input(node: Mapping[str, Any], input_type: str | None) -> bool:
        return any(
            e.get("link") is not None and (input_type is None or e.get("type") == input_type)
            for e in node.get("inputs") or []
        )

    def _first_linked_input(
        self, node: Mapping[str, Any], input_type: str | None, path: tuple[str, ...]
    ) -> Source:
        for entry in node.get("inputs") or []:
            link_id = entry.get("link")
            if link_id is None or (input_type is not None and entry.get("type") != input_type):
                continue
            origin, origin_slot = self._origin(link_id)
            return self._resolve(origin, origin_slot, path)
        return None
