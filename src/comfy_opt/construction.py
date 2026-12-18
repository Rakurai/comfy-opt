"""Construct a reviewable draft workflow from explicit editor choices and a catalog, offline.

`Choices` name the roles, each fed by its own image loader, and the operations: a catalog node
type, which of its inputs connect to a role or another operation, and chosen values. An
operation of an image-output class is the draft's expected output. A value left unchosen takes
its catalog default. Node ids follow the choices alone (loaders in role order, then operations in
listed order), so a draft rebuilt from edited choices keeps the identity of every node.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from comfy_opt.change import Blocker, Inspection, inspect_graph
from comfy_opt.core.bindings import IMAGE_LOADER_CLASSES
from comfy_opt.core.catalog import CatalogSource, NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import InputSlot
from comfy_opt.core.workflow_format import ApiWorkflow


@dataclass(frozen=True)
class Operation:
    """One node the editor chose. A connection maps an input name to a role or operation name and
    reads that node's first output."""

    name: str
    class_type: str
    connections: Mapping[str, str] = field(default_factory=dict)
    values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Choices:
    roles: tuple[str, ...]
    operations: tuple[Operation, ...]


@dataclass(frozen=True)
class Objection:
    """A choice the catalog cannot honor, with the operation and input it concerns."""

    operation: str
    input: str
    message: str


@dataclass(frozen=True)
class Unresolved:
    """An input the editor has not chosen and the catalog gives no default for."""

    operation: str
    input: str


@dataclass(frozen=True)
class Draft:
    choices: Choices
    catalog: NodeCatalog
    ids: Mapping[str, str]
    """Node id of each role's loader and each operation, by name."""
    graph: ApiWorkflow
    slots: tuple[InputSlot, ...]
    inspection: Inspection
    blockers: tuple[Blocker, ...]
    objections: tuple[Objection, ...] = ()
    unresolved: tuple[Unresolved, ...] = ()

    def node_id(self, name: str) -> str:
        return self.ids[name]

    def trace(self, role: str) -> tuple[str, ...]:
        """Node ids from the role's loader to the nearest output along the graph's links, or `()`
        when no output is reached."""
        start = self.ids[role]
        outputs = set(self.inspection.outputs)
        consumers: dict[str, list[str]] = {}
        for node_id, node in self.graph.items():
            for value in node["inputs"].values():
                if is_connection(value):
                    consumers.setdefault(value[0], []).append(node_id)
        paths: deque[tuple[str, ...]] = deque([(start,)])
        seen = {start}
        while paths:
            path = paths.popleft()
            if path[-1] in outputs:
                return path
            for nxt in consumers.get(path[-1], ()):
                if nxt not in seen:
                    seen.add(nxt)
                    paths.append((*path, nxt))
        return ()

    def with_value(self, operation: str, input: str, value: Any) -> Draft:
        raise NotImplementedError("editing a control is not built yet")


class _Fetched:
    """A source that answers with the catalog already read, so inspection asks nothing again."""

    def __init__(self, catalog: NodeCatalog) -> None:
        self._catalog = catalog

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        return self._catalog


def construct(choices: Choices, source: CatalogSource) -> Draft:
    """The draft `choices` describe against `source`. A source that cannot answer raises."""
    names = [*choices.roles, *(op.name for op in choices.operations)]
    if len(set(names)) != len(names):
        raise ComfyOptError("invalid_workflow", "role and operation names must be distinct", {})
    catalog = source.node_catalog(
        {op.class_type for op in choices.operations} | IMAGE_LOADER_CLASSES
    )
    loader = _loader_class(catalog)
    ids = {name: str(number) for number, name in enumerate(names, start=1)}

    graph: ApiWorkflow = {ids[role]: {"class_type": loader, "inputs": {}} for role in choices.roles}
    for op in choices.operations:
        inputs: dict[str, Any] = {}
        for name, reference in op.connections.items():
            if reference not in ids:
                raise ComfyOptError(
                    "invalid_workflow",
                    f"{op.name!r} connects {name!r} to {reference!r}: no such role or operation",
                    {"operation": op.name, "input": name},
                )
            inputs[name] = [ids[reference], 0]
        inputs.update(op.values)
        spec = catalog.nodes.get(op.class_type)
        for fact in spec.inputs if spec else ():
            if fact.name not in inputs and fact.default is not None:
                inputs[fact.name] = fact.default
        graph[ids[op.name]] = {"class_type": op.class_type, "inputs": inputs}

    slots = tuple(InputSlot(name=role, node_id=ids[role]) for role in choices.roles)
    inspection = inspect_graph(graph, _Fetched(catalog), revision="draft")
    return Draft(
        choices=choices,
        catalog=catalog,
        ids=ids,
        graph=graph,
        slots=slots,
        inspection=inspection,
        blockers=tuple(
            Blocker(kind="missing_image", node_id=slot.node_id, slot=slot.name) for slot in slots
        ),
    )


def _loader_class(catalog: NodeCatalog) -> str:
    for class_type in sorted(IMAGE_LOADER_CLASSES):
        spec = catalog.nodes.get(class_type)
        if spec and spec.outputs[:1] == ("IMAGE",):
            return class_type
    raise ComfyOptError(
        "unknown_node_type",
        "the catalog has no image loader that outputs IMAGE",
        {"expected": sorted(IMAGE_LOADER_CLASSES)},
    )
