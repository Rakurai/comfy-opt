"""Seed detection, resolution, draws and strategy (`docs/model.md`, Seeds and replicas).

Pure: no ComfyUI transport and no optimus. The runner supplies the assembled graph, the template,
the node catalog (or none), the goal pins, the chain seed, the run identity and the configured
replica count, and receives the seed tuples to submit and the strategy to report.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.locations import control_location
from comfy_opt.core.workflow_format import ApiWorkflow

SEED_NAMES = frozenset({"seed", "noise_seed", "rand_seed"})
"""Input keys that are seed inputs by name, compared case-insensitively."""

STANDALONE_RUN_IDENTITY = "evaluate"
"""The run identity of a standalone `clo evaluate` run."""

SEED_LIMIT = 2**64
"""Draws are integers in `0 .. SEED_LIMIT - 1`."""

Resolution = Literal["goal_pin", "surface", "random"]
SeedLabel = Literal["goal_pinned", "clamped_for_isolation", "random", "no_seed_inputs"]
SeedDetection = Literal["catalog", "names_only"]


@dataclass(frozen=True)
class SeedStrategy:
    """The label and the precedence step that decided it."""

    label: SeedLabel
    source: Literal["goal_pin", "surface", "random", "none"]

    def as_mapping(self) -> dict[str, str]:
        return {"label": self.label, "source": self.source}


@dataclass(frozen=True)
class SeedPlan:
    """What a run does about seeds.

    `inputs` are the detected seed inputs as locations (`control_location`: `"<node_id>.<key>"`
    with a dot or percent inside either part escaped, so two inputs never share a name), in graph
    order, each with its resolution. `replicas` holds one `{location: value}` mapping per replica
    to run, and `identities` names the exact node and input behind each location.
    """

    inputs: tuple[str, ...]
    resolutions: Mapping[str, Resolution]
    replicas: tuple[Mapping[str, int], ...]
    strategy: SeedStrategy
    detection: SeedDetection
    identities: Mapping[str, tuple[str, str]] = field(default_factory=dict)

    @property
    def replica_count(self) -> int:
        return len(self.replicas)


def chain_seed(first_commit: str, override: int | None = None) -> int:
    """The chain seed: `override` (`platform_config.chain_seed`) when set, otherwise a hash of
    the target's first commit, so later commits leave it unchanged."""
    if override is not None:
        return override
    return _digest(f"first-commit:{first_commit}")


def draw_seed(chain: int, run_identity: str, replica: int, seed_input: str) -> int:
    """A deterministic integer in `0 .. 2**64 - 1` for one input of one replica.

    Independent of Python's per-process string hashing.
    """
    return _digest(f"{chain}\x00{run_identity}\x00{replica}\x00{seed_input}")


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


@dataclass(frozen=True)
class SeedInput:
    """One seed input of an assembled graph, the step of the precedence that decided it and the
    value the graph holds there. `random` means the graph's value is not a decision: a run draws."""

    node_id: str
    key: str
    resolution: Resolution
    value: int


def resolve_seed_inputs(
    graph: ApiWorkflow,
    template: ApiWorkflow,
    catalog: NodeCatalog | None,
    pins: Iterable[PinnedInput],
) -> tuple[tuple[SeedInput, ...], SeedDetection]:
    """Detect and resolve each seed input of `graph` by precedence: a goal pin, then a surface
    override (the assembled value differs from the template's), otherwise a runner draw."""
    identities, detection = detect_seed_identities(graph, catalog)
    pinned = {(pin.node_id, pin.key) for pin in pins}
    found: list[SeedInput] = []
    for node_id, key in identities:
        value = graph[node_id]["inputs"][key]
        assert isinstance(value, int)  # detected as an integer input
        resolution: Resolution
        if (node_id, key) in pinned:
            resolution = "goal_pin"
        elif value != template.get(node_id, {}).get("inputs", {}).get(key):
            resolution = "surface"
        else:
            resolution = "random"
        found.append(SeedInput(node_id, key, resolution, value))
    return tuple(found), detection


def replica_count(inputs: Iterable[SeedInput], configured: int) -> int:
    """The replicas a run submits: the configured number when any seed is drawn, otherwise one."""
    return configured if any(i.resolution == "random" for i in inputs) else 1


def plan_seeds(
    graph: ApiWorkflow,
    template: ApiWorkflow,
    catalog: NodeCatalog | None,
    pins: Iterable[PinnedInput],
    chain: int,
    run_identity: str,
    replicas: int,
) -> SeedPlan:
    """Detect, resolve and draw. One replica runs when nothing is drawn, otherwise `replicas`."""
    resolved, detection = resolve_seed_inputs(graph, template, catalog, pins)
    names = {control_location(i.node_id, i.key): i for i in resolved}
    resolutions: dict[str, Resolution] = {name: i.resolution for name, i in names.items()}
    seeds = tuple(
        {
            name: draw_seed(chain, run_identity, index, name)
            if i.resolution == "random"
            else i.value
            for name, i in names.items()
        }
        for index in range(replica_count(resolved, replicas))
    )
    identities = {name: (i.node_id, i.key) for name, i in names.items()}
    return SeedPlan(tuple(names), resolutions, seeds, _strategy(resolutions), detection, identities)


def _strategy(resolutions: Mapping[str, Resolution]) -> SeedStrategy:
    values = set(resolutions.values())
    if not values:
        return SeedStrategy("no_seed_inputs", "none")
    if values == {"goal_pin"}:
        return SeedStrategy("goal_pinned", "goal_pin")
    if "surface" in values:
        return SeedStrategy("clamped_for_isolation", "surface")
    return SeedStrategy("random", "random")


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _digest(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
