"""Merge surfaces into the template and substitute trusted references: the graph ComfyUI gets.

The only point where trusted values enter the data flow toward ComfyUI (ADR-0013). The result
is never written anywhere; a run keeps only `graph_sha256` of what it submitted.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from comfy_opt.core.checks import SURFACES_DIR, TEMPLATE_FILE
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.goal_files import load_goal
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.yaml_mapping import read_mapping

IMAGE_OUTPUT_CLASSES = frozenset({"SaveImage"})
"""Class types whose nodes are the expected outputs of an image run."""

SEED_KEYS = frozenset({"seed", "noise_seed", "rand_seed"})

_REFERENCE = re.compile(r"\{\{([^{}\s]+)\}\}")


def _invalid_template(message: str, file: str = TEMPLATE_FILE) -> ComfyOptError:
    return ComfyOptError("invalid_template", f"{file}: {message}", {"file": file})


def _read_template(target: Path) -> ApiWorkflow:
    try:
        document = json.loads((target / TEMPLATE_FILE).read_bytes())
    except OSError:
        raise _invalid_template("cannot be read") from None
    except ValueError:
        raise _invalid_template("is not valid json") from None
    if not isinstance(document, dict):
        raise _invalid_template("must be a json object")
    for node_id, node in document.items():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            raise _invalid_template(f"node {node_id!r} has no inputs mapping")
    graph: ApiWorkflow = document
    return graph


def _merge_surfaces(target: Path, graph: ApiWorkflow) -> None:
    for path in sorted((target / SURFACES_DIR).glob("*.yaml")):
        file = f"{SURFACES_DIR}/{path.name}"
        document = read_mapping(path, "invalid_template", file)
        for raw_id, values in document.items():
            node_id = str(raw_id)
            if not isinstance(values, Mapping):
                raise _invalid_template("must map node IDs to mappings of inputs", file)
            node = graph.get(node_id)
            if node is None:
                raise _invalid_template(f"names node {node_id}, which the template lacks", file)
            inputs = node["inputs"]
            for name, value in values.items():
                key = str(name)
                if key not in inputs or is_connection(inputs[key]):
                    raise _invalid_template(
                        f"names {node_id}.{key}, which is not a value input", file
                    )
                inputs[key] = value


def _apply_pins(
    graph: ApiWorkflow,
    pins: tuple[PinnedInput, ...],
    held: Mapping[str, Mapping[str, Any]],
) -> None:
    for pin in pins:
        node = graph.get(pin.node_id)
        if node is None or pin.key not in node["inputs"]:
            raise _invalid_template(f"pinned input {pin.node_id}.{pin.key} names no template input")
        if pin.key in held.get(pin.node_id, {}):
            node["inputs"][pin.key] = held[pin.node_id][pin.key]
        elif not pin.trusted:
            node["inputs"][pin.key] = pin.value


def _substitute(graph: ApiWorkflow, variables: Mapping[str, str]) -> None:
    for node_id, node in graph.items():
        inputs = node["inputs"]
        for key, value in inputs.items():
            if not isinstance(value, str):
                continue

            def replace(match: re.Match[str], node_id: str = node_id, key: str = key) -> str:
                name = match.group(1)
                if name not in variables:
                    raise ComfyOptError(
                        "unresolved_reference",
                        f"reference {{{{{name}}}}} in {node_id}.{key} has no trusted variable",
                        {"reference": name, "node_id": node_id, "key": key},
                    )
                return variables[name]

            inputs[key] = _REFERENCE.sub(replace, value)


def assemble_target(target: Path, trusted_dir: Path | None = None) -> ApiWorkflow:
    """The API graph for `target`'s current files.

    Merges every `surfaces/*.yaml` value into `template.json` by node ID, then applies each goal
    pin (the sidecar's value when it holds one), then replaces each `{{name}}` in a string input
    with the sidecar's trusted variable. Output is a pure function of the files, so unchanged
    files give a byte-identical graph. A surface entry naming a missing node or a connection
    input raises `invalid_template`; a reference with no trusted variable raises
    `unresolved_reference`, naming the reference and its node and input, never a value.
    """
    graph = _read_template(target)
    _merge_surfaces(target, graph)
    partition = load_goal(target, trusted_dir)
    trusted = partition.trusted
    _apply_pins(
        graph,
        partition.goal.pinned_inputs,
        trusted.pinned_input_values if trusted else {},
    )
    _substitute(graph, trusted.variables if trusted else {})
    return graph


def graph_sha256(graph: Mapping[str, object]) -> str:
    """Hex digest of the graph's canonical JSON (sorted keys, no whitespace)."""
    canonical = json.dumps(graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def seed_inputs(graph: ApiWorkflow) -> dict[str, int]:
    """Each seed input of `graph` as `"<node_id>.<key>": value`.

    A seed input is an integer (not a boolean, not a connection) under a key in `SEED_KEYS`,
    compared case-insensitively. Values are reported as the graph holds them.
    """
    seeds: dict[str, int] = {}
    for node_id, node in graph.items():
        for key, value in node.get("inputs", {}).items():
            if key.lower() in SEED_KEYS and isinstance(value, int) and not isinstance(value, bool):
                seeds[f"{node_id}.{key}"] = value
    return seeds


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
