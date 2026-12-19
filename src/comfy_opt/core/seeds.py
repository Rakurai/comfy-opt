"""Seed detection and replica derivation (`docs/model.md`, Seeds and replicas).

Pure: no ComfyUI transport and no optimus. Replica 0 submits the workflow's own seed values; each
later replica changes only the seed inputs, each to a value derived from that input's stored value
and the replica index.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.workflow_file import is_connection
from comfy_opt.core.workflow_format import ApiWorkflow

SEED_NAMES = frozenset({"seed", "noise_seed", "rand_seed"})
"""Input keys that are seed inputs by name, compared case-insensitively."""

SEED_LIMIT = 2**64
"""Derived seeds are integers in `0 .. SEED_LIMIT - 1`."""

SeedDetection = Literal["catalog", "names_only"]


@dataclass(frozen=True)
class SeedPlan:
    """What a run does about seeds.

    `inputs` are the detected seed inputs as `"<node_id>.<key>"`, in graph order. `replicas` holds
    one `{input: value}` mapping per replica to run.
    """

    inputs: tuple[str, ...]
    replicas: tuple[Mapping[str, int], ...]
    detection: SeedDetection

    @property
    def replica_count(self) -> int:
        return len(self.replicas)


def derive_seed(stored: int, replica: int) -> int:
    """The seed of replica `replica` for an input that stores `stored`: an integer in
    `0 .. 2**64 - 1`, independent of Python's per-process string hashing."""
    return _digest(f"{stored}\x00{replica}")


def detect_seed_inputs(
    graph: ApiWorkflow, catalog: NodeCatalog | None
) -> tuple[tuple[str, ...], SeedDetection]:
    """Seed inputs of `graph` as `"<node_id>.<key>"` in graph order, and how they were found."""
    identities, detection = detect_seed_identities(graph, catalog)
    return tuple(f"{node_id}.{key}" for node_id, key in identities), detection


def detect_seed_identities(
    graph: ApiWorkflow, catalog: NodeCatalog | None
) -> tuple[tuple[tuple[str, str], ...], SeedDetection]:
    """Seed inputs of `graph` as exact `(node_id, key)` pairs in graph order, and how found.

    An integer (not a boolean, not a connection) is a seed input when its key is in `SEED_NAMES`
    or the catalog marks that input of the node's class `control_after_generate`. Without a
    catalog, or for a class it does not list, names alone decide.
    """
    marked: dict[str, frozenset[str]] = {}
    if catalog is not None:
        marked = {
            class_type: frozenset(i.name for i in spec.inputs if i.control_after_generate)
            for class_type, spec in catalog.nodes.items()
        }
    found: list[tuple[str, str]] = []
    for node_id, node in graph.items():
        by_catalog = marked.get(node.get("class_type", ""), frozenset())
        for key, value in node.get("inputs", {}).items():
            if not _is_integer(value) or is_connection(value):
                continue
            if key.lower() in SEED_NAMES or key in by_catalog:
                found.append((node_id, key))
    return tuple(found), "names_only" if catalog is None else "catalog"


def plan_seeds(graph: ApiWorkflow, catalog: NodeCatalog | None, replicas: int) -> SeedPlan:
    """Detect the seed inputs and derive each replica's values.

    Replica 0 holds the stored values. Later replicas derive from them, so the same workflow
    always renders the same replicas. One replica runs when the graph has no seed input,
    otherwise `replicas`.
    """
    inputs, detection = detect_seed_inputs(graph, catalog)
    stored = {name: _stored(graph, name) for name in inputs}
    count = replicas if inputs else 1
    seeds = tuple(
        {
            name: value if index == 0 else derive_seed(value, index)
            for name, value in stored.items()
        }
        for index in range(count)
    )
    return SeedPlan(inputs, seeds, detection)


def _stored(graph: ApiWorkflow, name: str) -> int:
    value = _value_at(graph, name)
    assert isinstance(value, int)  # detected as an integer input
    return value


def _value_at(graph: ApiWorkflow, name: str) -> Any:
    node_id, key = name.split(".", 1)
    return graph.get(node_id, {}).get("inputs", {}).get(key)


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _digest(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
