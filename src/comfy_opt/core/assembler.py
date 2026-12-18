"""Merge surfaces and pins into the template: the graph ComfyUI gets.

The result is never written anywhere; a run keeps only `graph_sha256` of what it submitted.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.template import SURFACES_DIR, invalid_template, read_template
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.workflow_inputs import read_declarations
from comfy_opt.core.yaml_mapping import read_mapping

IMAGE_OUTPUT_CLASSES = frozenset({"SaveImage"})
"""Class types whose nodes are the expected outputs of an image run."""


def is_json_value(value: object) -> bool:
    try:
        json.dumps(value, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        return False
    return True


def _merge_surfaces(target: Path, graph: ApiWorkflow) -> None:
    for path in sorted((target / SURFACES_DIR).glob("*.yaml")):
        file = f"{SURFACES_DIR}/{path.name}"
        document = read_mapping(path, "invalid_template", file)
        for raw_id, values in document.items():
            node_id = str(raw_id)
            if not isinstance(values, Mapping):
                raise invalid_template("must map node IDs to mappings of inputs", file)
            node = graph.get(node_id)
            if node is None:
                raise invalid_template(f"names node {node_id}, which the template lacks", file)
            inputs = node["inputs"]
            for name, value in values.items():
                key = str(name)
                if key not in inputs or is_connection(inputs[key]):
                    raise invalid_template(
                        f"names {node_id}.{key}, which is not a value input", file
                    )
                if not is_json_value(value):
                    raise invalid_template("holds a value that is not json data", file)
                inputs[key] = value


def _apply_pins(graph: ApiWorkflow, pins: tuple[PinnedInput, ...]) -> None:
    for pin in pins:
        node = graph.get(pin.node_id)
        if node is None or pin.key not in node["inputs"]:
            raise invalid_template(f"pinned input {pin.node_id}.{pin.key} names no template input")
        node["inputs"][pin.key] = pin.value


def assemble_with_pins(target: Path, pins: tuple[PinnedInput, ...]) -> ApiWorkflow:
    """The API graph for `target`'s template and surfaces with `pins` applied.

    Merges every `surfaces/*.yaml` value into `template.json` by node ID, then applies each pin.
    Output is a pure function of the files and pins, so unchanged files give a byte-identical
    graph. A surface entry naming a missing node or a connection input raises `invalid_template`.
    """
    graph = read_template(target)
    _merge_surfaces(target, graph)
    _apply_pins(graph, pins)
    return graph


def assemble_target(target: Path) -> ApiWorkflow:
    """The API graph for `target`'s current files, pinned by the pins it declares."""
    return assemble_with_pins(target, read_declarations(target).pins)


def graph_sha256(graph: Mapping[str, object]) -> str:
    """Hex digest of the graph's canonical JSON (sorted keys, no whitespace)."""
    canonical = json.dumps(graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def expected_outputs(graph: ApiWorkflow) -> tuple[str, ...]:
    """Node IDs of the graph's `IMAGE_OUTPUT_CLASSES` nodes, in the graph's own order."""
    return tuple(
        node_id for node_id, node in graph.items() if node.get("class_type") in IMAGE_OUTPUT_CLASSES
    )


def wire_references(graph: ApiWorkflow, uploaded: Mapping[str, str]) -> ApiWorkflow:
    """A copy of `graph` with each node in `uploaded` (node ID to stored file name) reading that
    file as its `image` input."""
    wired: ApiWorkflow = copy.deepcopy(graph)
    for node_id, stored in uploaded.items():
        wired[node_id]["inputs"]["image"] = stored
    return wired
