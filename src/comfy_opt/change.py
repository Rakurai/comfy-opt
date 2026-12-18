"""Inspect an accepted workflow version and prepare a proposed change to it, before any render.

A version is a target's committed files; a proposal is its uncommitted edit, as the Check hook
receives it. Inspection reads only the committed files and bytes, so an uncommitted edit is never
attributed to the version. `inspect_graph` describes any assembled graph against a catalog source
and is the helper preparation reuses for the candidate; `inspect_version` adds what only the
committed files know (pins, freezes, image bindings). Both return blockers instead of raising:
unavailable resources, missing images and failed discovery leave the version inspectable and never
alter it. `prepare_change` is specified by `tests/test_prepare_change.py` and not yet implemented.
`catalog` facts reach `InputSpec` and `NodeSpec` through the facade's single `node_info` parser.
"""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.assembler import assemble_with_pins, expected_outputs
from comfy_opt.core.bindings import Bindings, image_exists, load_bindings
from comfy_opt.core.catalog import CatalogSource, InputSpec, NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import InputSlot
from comfy_opt.core.goal_files import load_optional_goal
from comfy_opt.core.policy import load_freezes
from comfy_opt.core.seeds import detect_seed_identities
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.proposal_check import committed_bytes, export_parent, head_revision

type BlockerKind = Literal["missing_image", "missing_resource", "discovery_failed"]
type ChangeKind = Literal["added", "removed", "changed"]


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True)


class Link(_Value):
    """One connection into an input, with the port type the catalog declares for it."""

    name: str
    source_node: str
    source_slot: int
    type: str | None


class Control(_Value):
    """A value input: its effective value and the catalog's facts about it."""

    name: str
    value: Any
    type: str | None
    default: Any
    minimum: int | float | None
    maximum: int | float | None
    choices: tuple[str, ...] | None
    description: str | None
    seed: bool
    frozen: bool
    pinned: bool


class InspectedNode(_Value):
    node_id: str
    class_type: str
    description: str | None
    controls: tuple[Control, ...]
    links: tuple[Link, ...]

    def control(self, name: str) -> Control:
        return next(c for c in self.controls if c.name == name)


class Blocker(_Value):
    """Something that stops execution but not review."""

    kind: BlockerKind
    node_id: str | None = None
    key: str | None = None
    slot: str | None = None
    alternatives: tuple[str, ...] = ()


class Inspection(_Value):
    revision: str
    nodes: tuple[InspectedNode, ...]
    outputs: tuple[str, ...]
    blockers: tuple[Blocker, ...]
    inputs: Mapping[str, str]
    """Bound slot name to the sha256 of its committed image: the input identities a review saw."""
    purposes: Mapping[str, str]
    """Bound slot name to the purpose its binding states."""

    def node(self, node_id: str) -> InspectedNode:
        return next(n for n in self.nodes if n.node_id == node_id)


class NodeChange(_Value):
    node_id: str
    kind: ChangeKind
    before: str | None
    after: str | None


class ControlChange(_Value):
    node_id: str
    key: str
    kind: ChangeKind
    before: Any
    after: Any


class Edge(_Value):
    node_id: str
    key: str
    source_node: str
    source_slot: int


class LinkChange(_Value):
    node_id: str
    key: str
    kind: ChangeKind
    before: Edge | None
    after: Edge | None


class Difference(_Value):
    nodes: tuple[NodeChange, ...]
    controls: tuple[ControlChange, ...]
    links: tuple[LinkChange, ...]
    preserved_links: tuple[Edge, ...]


class Candidate(_Value):
    base: str
    difference: Difference
    objections: tuple[str, ...]
    blockers: tuple[Blocker, ...]

    @property
    def ready(self) -> bool:
        raise NotImplementedError


_NO_FACTS = InputSpec(name="", kind="widget")
_Pair = tuple[str, str]


def inspect_version(target: Path, source: CatalogSource) -> Inspection:
    """The committed version of `target`, with `source`'s facts about its nodes.

    No `goal.yaml` means no pins and no image slots. A malformed committed file raises.
    """
    revision = head_revision(target)
    with tempfile.TemporaryDirectory(prefix="comfy-opt-version-") as scratch:
        base = Path(scratch)
        export_parent(target, base)
        goal = load_optional_goal(base)
        pins = goal.pinned_inputs if goal else ()
        graph = assemble_with_pins(base, pins)
        frozen = {(entry.node_id, entry.key) for entry in load_freezes(base)}
        bindings = load_bindings(base)
    inspection = inspect_graph(
        graph,
        source,
        revision=revision,
        frozen=frozen,
        pinned={(pin.node_id, pin.key) for pin in pins},
    )
    blockers, inputs, purposes = _images(target, goal.input_slots if goal else (), bindings)
    return inspection.model_copy(
        update={
            "blockers": (*inspection.blockers, *blockers),
            "inputs": inputs,
            "purposes": purposes,
        }
    )


def inspect_graph(
    graph: ApiWorkflow,
    source: CatalogSource,
    *,
    revision: str,
    frozen: Collection[_Pair] = (),
    pinned: Collection[_Pair] = (),
) -> Inspection:
    """What `source` says about `graph`'s nodes, as (node id, key) facts the caller supplies.

    A failed discovery is the blocker `discovery_failed`, and no resource is then judged. Image
    inputs are the caller's: the result has none and no image blockers.
    """
    blockers: list[Blocker] = []
    catalog: NodeCatalog | None = None
    try:
        catalog = source.node_catalog({node["class_type"] for node in graph.values()})
    except ComfyOptError:
        blockers.append(Blocker(kind="discovery_failed"))
    seeds = set(detect_seed_identities(graph, catalog)[0])
    nodes: list[InspectedNode] = []
    for node_id, node in graph.items():
        spec = catalog.nodes.get(node["class_type"]) if catalog else None
        facts = {i.name: i for i in spec.inputs} if spec else {}
        controls: list[Control] = []
        links: list[Link] = []
        for name, value in node["inputs"].items():
            fact = facts.get(name, _NO_FACTS)
            if is_connection(value):
                links.append(
                    Link(name=name, source_node=value[0], source_slot=value[1], type=fact.type)
                )
                continue
            controls.append(
                Control(
                    name=name,
                    value=value,
                    type=fact.type,
                    default=fact.default,
                    minimum=fact.minimum,
                    maximum=fact.maximum,
                    choices=fact.choices,
                    description=fact.description,
                    seed=(node_id, name) in seeds,
                    frozen=(node_id, name) in frozen,
                    pinned=(node_id, name) in pinned,
                )
            )
            if fact.choices is not None and isinstance(value, str) and value not in fact.choices:
                blockers.append(
                    Blocker(
                        kind="missing_resource",
                        node_id=node_id,
                        key=name,
                        alternatives=fact.choices,
                    )
                )
        nodes.append(
            InspectedNode(
                node_id=node_id,
                class_type=node["class_type"],
                description=spec.description if spec else None,
                controls=tuple(controls),
                links=tuple(links),
            )
        )
    return Inspection(
        revision=revision,
        nodes=tuple(nodes),
        outputs=expected_outputs(graph),
        blockers=tuple(blockers),
        inputs={},
        purposes={},
    )


def _images(
    target: Path, slots: tuple[InputSlot, ...], bindings: Bindings
) -> tuple[list[Blocker], dict[str, str], dict[str, str]]:
    """Blockers for slots without a usable image, and the identity and purpose of the others."""
    declared = {slot.name for slot in slots}
    for binding in bindings.entries:
        if binding.slot not in declared:
            raise ComfyOptError(
                "invalid_bindings",
                f"binding for slot {binding.slot!r} names no declared input slot",
                {"slot": binding.slot},
            )
    bound = {entry.slot: entry for entry in bindings.entries}
    blockers: list[Blocker] = []
    inputs: dict[str, str] = {}
    purposes: dict[str, str] = {}
    for slot in slots:
        entry = bound.get(slot.name)
        content = _committed_image(target, entry.image) if entry else None
        if entry:
            purposes[slot.name] = entry.purpose
        if content is None:
            blockers.append(Blocker(kind="missing_image", node_id=slot.node_id, slot=slot.name))
        else:
            inputs[slot.name] = hashlib.sha256(content).hexdigest()
    return blockers, inputs, purposes


def _committed_image(target: Path, image: str) -> bytes | None:
    """The committed bytes of `image`, only while the checkout still holds exactly those bytes:
    a run uploads the checkout's file, so a deleted or edited one is not the version's image."""
    try:
        committed = committed_bytes(target, image)
    except ComfyOptError:
        return None
    if not image_exists(target, image) or (target / image).read_bytes() != committed:
        return None
    return committed


def prepare_change(
    target: Path,
    source: CatalogSource,
    *,
    platform_policy: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str] | None = None,
) -> Candidate:
    raise NotImplementedError
