"""What the SDK editor is told about one selected node of an accepted workflow version.

`discover` reads only: it inspects the committed version, then asks the catalog source for the
types that match the selected node's own type and keeps those that could take its place with
every current connection kept. The facts are those of the version. They carry no grant, scope,
policy or driver, so a person's request and a search read the same answer. Nothing here edits,
approves or runs; `prepare_change` still judges any edit the editor proposes.

Delivery stays compact and safe: the selected node's links and values, the alternatives'
declared ports and controls, and the selected node's missing resources. The graph's other
nodes, the checkout's paths and the bound images are not part of the facts.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from comfy_opt.change import Blocker, InspectedNode, inspect_version
from comfy_opt.core.catalog import CatalogSource, InputSpec, NodeCatalog, NodeSpec
from comfy_opt.core.errors import ComfyOptError

type Outcome = Literal["found", "none_known", "incomplete", "unavailable"]
"""`found`: at least one alternative fits. `none_known`: the catalog answered and none fits.
`incomplete`: the answer named types without defining them. `unavailable`: no usable answer."""


class MatchingSource(CatalogSource, Protocol):
    """A catalog source that can also return every definition matching a query."""

    def node_matches(self, query: str) -> NodeCatalog: ...


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True)


class Consumer(_Value):
    """An input elsewhere in the graph that reads one of the selected node's outputs."""

    node_id: str
    input: str
    slot: int
    type: str | None


class Alternative(_Value):
    """An installed type that could replace the selected node, as the catalog declares it."""

    class_type: str
    description: str | None
    outputs: tuple[str, ...]
    ports: tuple[InputSpec, ...]
    """The connections it takes, required or optional."""
    controls: tuple[InputSpec, ...]
    """The values it takes, with defaults, bounds, choices and descriptions."""


class Facts(_Value):
    node: InspectedNode
    """The selected node: its type, inbound links and the values it can change."""
    consumers: tuple[Consumer, ...]
    alternatives: tuple[Alternative, ...]
    outcome: Outcome
    missing_resources: tuple[Blocker, ...]


def discover(target: Path, source: MatchingSource, node_id: str) -> Facts:
    """The facts about `node_id` in `target`'s committed version.

    An id the version lacks raises as `Inspection.node` does. A catalog that cannot answer is an
    outcome, not an error: the selected node stays inspectable from the committed files.
    """
    inspection = inspect_version(target, source)
    node = inspection.node(node_id)
    consumers = tuple(
        Consumer(node_id=other.node_id, input=link.name, slot=link.source_slot, type=link.type)
        for other in inspection.nodes
        for link in other.links
        if link.source_node == node_id
    )
    missing = tuple(
        blocker
        for blocker in inspection.blockers
        if blocker.kind == "missing_resource" and blocker.node_id == node_id
    )
    alternatives: tuple[Alternative, ...] = ()
    try:
        matches = source.node_matches(node.class_type)
    except ComfyOptError as error:
        outcome: Outcome = "incomplete" if error.code == "catalog_unresolved" else "unavailable"
    else:
        alternatives = tuple(
            _alternative(spec)
            for name, spec in sorted(matches.nodes.items())
            if name != node.class_type and _fits(spec, node, consumers)
        )
        outcome = "found" if alternatives else "none_known"
    return Facts(
        node=node,
        consumers=consumers,
        alternatives=alternatives,
        outcome=outcome,
        missing_resources=missing,
    )


def _fits(spec: NodeSpec, node: InspectedNode, consumers: tuple[Consumer, ...]) -> bool:
    """Whether `spec` takes every current connection by name and type, needs no connection the
    node lacks, and offers each consumer the type it reads at the slot it reads."""
    ports = {i.name: i for i in spec.inputs if i.kind == "link"}
    kept = {link.name for link in node.links}
    return (
        all(link.name in ports and ports[link.name].type == link.type for link in node.links)
        and all(name in kept for name, port in ports.items() if port.required)
        and all(
            consumer.slot < len(spec.outputs) and spec.outputs[consumer.slot] == consumer.type
            for consumer in consumers
        )
    )


def _alternative(spec: NodeSpec) -> Alternative:
    return Alternative(
        class_type=spec.class_type,
        description=spec.description,
        outputs=spec.outputs,
        ports=tuple(i for i in spec.inputs if i.kind == "link"),
        controls=tuple(i for i in spec.inputs if i.kind == "widget"),
    )
