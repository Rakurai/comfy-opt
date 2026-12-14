"""Builders for small hand-written UI-format workflows.

A UI workflow stores each connection twice: in the top-level `links` list as
`[link_id, origin_node, origin_slot, target_node, target_slot, type]`, and on both nodes
(`outputs[].links`, `inputs[].link`). Mode 0 is active, 2 is muted, 4 is bypassed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent.parent / "fixtures"

ACTIVE, MUTED, BYPASSED = 0, 2, 4


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def ui_node(
    node_id: int,
    node_type: str,
    *,
    mode: int = ACTIVE,
    inputs: list[tuple[str, str]] | None = None,
    outputs: list[str] | None = None,
    widgets: list[Any] | None = None,
) -> dict[str, Any]:
    """`inputs` are (name, type) link slots; `outputs` are output types, in slot order.

    Connections are attached by `ui_workflow`.
    """
    node: dict[str, Any] = {
        "id": node_id,
        "type": node_type,
        "mode": mode,
        "inputs": [{"name": n, "type": t, "link": None} for n, t in (inputs or [])],
        "outputs": [
            {"name": t, "type": t, "links": [], "slot_index": i}
            for i, t in enumerate(outputs or [])
        ],
    }
    if widgets is not None:
        node["widgets_values"] = widgets
    return node


def ui_workflow(
    nodes: list[dict[str, Any]], edges: list[tuple[int, int, int, int]], **extra: Any
) -> dict[str, Any]:
    """`edges` are (origin_node, origin_slot, target_node, target_input_index)."""
    by_id = {n["id"]: n for n in nodes}
    links: list[list[Any]] = []
    for link_id, (origin, origin_slot, target, target_index) in enumerate(edges, start=1):
        link_type = by_id[origin]["outputs"][origin_slot]["type"]
        links.append([link_id, origin, origin_slot, target, target_index, link_type])
        by_id[origin]["outputs"][origin_slot]["links"].append(link_id)
        by_id[target]["inputs"][target_index]["link"] = link_id
    return {"nodes": nodes, "links": links, "groups": [], "extra": {}, "version": 0.4, **extra}
