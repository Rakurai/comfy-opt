"""Construct a reviewable draft workflow from explicit editor choices and a catalog, offline.

`Choices` name the roles, each fed by its own image loader, and the operations: a catalog node
type, which of its inputs connect to a role or another operation, and chosen values. An
operation of an image-output class is the draft's expected output. A value left unchosen takes
its catalog default. Node ids follow the position of each role and operation (loaders in role
order, then operations in listed order). They stay the same while the roles and operations are
the same list, as when a control's value is edited; adding, removing or reordering one renumbers
the nodes after it.

What the catalog cannot honor is returned on the draft as `objections`, and a required input
nothing supplies as `unresolved`: both leave the draft reviewable and never raise.

`restructure` edits an existing version in memory instead: it inserts an operation on a chosen
connection and removes an image input with the nodes only that input fed. The supplied graph,
slots and bindings are never changed. The result carries the new ones, the graph difference
taken from the two graphs, and objections (the grant, the catalog, frozen inputs, pins and bound
images); an objection leaves the result reviewable and never raises.
"""

from __future__ import annotations

import copy
from collections import deque
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from comfy_opt.change import (
    Blocker,
    Difference,
    Inspection,
    catalog_objections,
    dangling_links,
    graph_difference,
    inspect_graph,
    scope_objections,
)
from comfy_opt.core.bindings import IMAGE_LOADER_CLASSES, Bindings
from comfy_opt.core.catalog import CatalogSource, InputSpec, NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import InputSlot, PinnedInput
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.proposal_check import bound_nodes, canonical, graph_objections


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
    """A choice the catalog cannot honor: the operation (`None` for the draft as a whole) and input
    it concerns, if any, and what to change."""

    operation: str | None
    input: str | None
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
        """A new draft with `input` of `operation` set to `value` and the roles and operations
        otherwise as they were. A choice the catalog cannot honor, including an operation that is
        not in the draft, comes back as an objection."""
        if all(op.name != operation for op in self.choices.operations):
            message = f"no operation named {operation!r}; edit one of the draft's operations"
            return replace(
                self, objections=(*self.objections, Objection(operation, input, message))
            )
        operations = tuple(
            replace(op, values={**op.values, input: value}) if op.name == operation else op
            for op in self.choices.operations
        )
        return construct(replace(self.choices, operations=operations), _Fetched(self.catalog))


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

    produces = {role: _first_output(catalog, loader) for role in choices.roles}
    produces.update({op.name: _first_output(catalog, op.class_type) for op in choices.operations})
    graph: ApiWorkflow = {ids[role]: {"class_type": loader, "inputs": {}} for role in choices.roles}
    objections: list[Objection] = []
    links: dict[str, dict[str, str]] = {}
    unresolved: list[Unresolved] = []
    for op in choices.operations:
        spec = catalog.nodes.get(op.class_type)
        facts = {fact.name: fact for fact in spec.inputs} if spec else {}
        inputs: dict[str, Any] = {}

        def object_to(input: str | None, message: str, op: Operation = op) -> None:
            objections.append(Objection(op.name, input, message))

        if spec is None:
            object_to(None, f"{op.class_type!r} is not in the catalog; choose an installed type")
        for name, reference in op.connections.items():
            fact = facts.get(name)
            if reference not in ids:
                object_to(name, f"{name!r} connects to {reference!r}, not a role or operation")
            elif spec and fact is None:
                object_to(name, f"{op.class_type!r} has no input {name!r} to connect")
            else:
                inputs[name] = [ids[reference], 0]
                links.setdefault(op.name, {})[name] = reference
                source_type = produces[reference]
                if fact and fact.type and source_type and fact.type != source_type:
                    object_to(
                        name,
                        f"{name!r} takes {fact.type}, but {reference!r} outputs {source_type}",
                    )
        for name, value in op.values.items():
            fact = facts.get(name)
            if name in op.connections:
                object_to(name, f"{name!r} is connected; a value cannot replace the connection")
            elif spec and fact is None:
                object_to(name, f"{op.class_type!r} has no input {name!r} to set")
            elif is_connection(value) or (fact and fact.kind == "link"):
                object_to(name, f"{name!r} takes a value here; connect it through connections")
            else:
                inputs[name] = value
                if fact and (problem := _outside_catalog(fact, value)):
                    object_to(name, f"{name!r} {problem}")
        for fact in spec.inputs if spec else ():
            if fact.name not in inputs and fact.default is not None:
                inputs[fact.name] = fact.default
            elif fact.name not in inputs and fact.required:
                unresolved.append(Unresolved(op.name, fact.name))
        graph[ids[op.name]] = {"class_type": op.class_type, "inputs": inputs}

    for op_name, op_links in links.items():
        for name, reference in op_links.items():
            if op_name in _upstream(links, reference):
                message = f"{name!r} connects to {reference!r}, which leads back to {op_name!r}"
                objections.append(Objection(op_name, name, f"{message}; connect an earlier node"))

    slots = tuple(InputSlot(name=role, node_id=ids[role]) for role in choices.roles)
    inspection = inspect_graph(graph, _Fetched(catalog), revision="draft")
    if not inspection.outputs:
        objections.append(
            Objection(None, None, "no operation is an image output, so a render retains nothing")
        )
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
        objections=tuple(objections),
        unresolved=tuple(unresolved),
    )


def _first_output(catalog: NodeCatalog, class_type: str) -> str | None:
    spec = catalog.nodes.get(class_type)
    return spec.outputs[0] if spec and spec.outputs else None


def _upstream(links: Mapping[str, Mapping[str, str]], start: str) -> set[str]:
    """`start` and every operation it connects to, directly or through others."""
    found: set[str] = set()
    pending = [start]
    while pending:
        name = pending.pop()
        if name not in found:
            found.add(name)
            pending.extend(links.get(name, {}).values())
    return found


_NUMERIC_TYPES: Mapping[str, tuple[type, ...]] = {"INT": (int,), "FLOAT": (int, float)}


def _outside_catalog(fact: InputSpec, value: Any) -> str | None:
    """What is wrong with `value` for `fact`'s type, choices or bounds, or `None`."""
    if fact.choices is not None and value not in fact.choices:
        return f"= {value!r} is not a choice; use one of {', '.join(fact.choices)}"
    numeric = fact.type in _NUMERIC_TYPES
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    if numeric and not (is_number and isinstance(value, _NUMERIC_TYPES[fact.type or ""])):
        return f"= {value!r} is not {'an' if fact.type == 'INT' else 'a'} {fact.type} value"
    if fact.minimum is None and fact.maximum is None:
        return None
    within = is_number and (
        (fact.minimum is None or value >= fact.minimum)
        and (fact.maximum is None or value <= fact.maximum)
    )
    if within:
        return None
    return f"= {value!r} is outside the allowed {fact.minimum} to {fact.maximum}"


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


@dataclass(frozen=True)
class Insertion:
    """A new node `node_id` of `class_type` on the connection `on` (consumer id, input name): its
    `input` reads what that connection read, and the consumer then reads the new node. Unchosen
    inputs take the catalog default."""

    node_id: str
    class_type: str
    on: tuple[str, str]
    input: str
    values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Removal:
    """Removal of a slot with its binding and loader. Each node in `bypass` goes too, and its
    consumers read what the named input of that node read."""

    slot: str
    bypass: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Edit:
    insertions: tuple[Insertion, ...] = ()
    removals: tuple[Removal, ...] = ()


@dataclass(frozen=True)
class Restructured:
    graph: ApiWorkflow
    slots: tuple[InputSlot, ...]
    bindings: Bindings
    difference: Difference
    objections: tuple[str, ...]


def restructure(
    graph: ApiWorkflow,
    edit: Edit,
    *,
    slots: Iterable[InputSlot],
    bindings: Bindings,
    catalog: NodeCatalog,
    scope: Collection[str],
    pins: Iterable[PinnedInput] = (),
    frozen: Collection[tuple[str, str]] = (),
) -> Restructured:
    """`graph` with `edit` applied, judged against the caller's node-id `scope` grant, the
    `catalog`, the `frozen` inputs, the `pins` and the bound images of the slots it keeps."""
    result = copy.deepcopy(graph)
    kept = list(slots)
    entries = list(bindings.entries)
    found: list[str] = []
    for insertion in edit.insertions:
        found.extend(_insert(result, insertion, catalog))
    for removal in edit.removals:
        slot = next((s for s in kept if s.name == removal.slot), None)
        if slot is None:
            found.append(f"The version has no slot {removal.slot}; remove one of its slots.")
            continue
        kept.remove(slot)
        entries = [entry for entry in entries if entry.slot != slot.name]
        found.extend(_remove(result, removal, slot.node_id))
    difference = graph_difference(graph, result)
    found.extend(scope_objections(difference, set(scope)))
    found.extend(dangling_links(result))
    found.extend(catalog_objections(result, catalog, difference))
    new_bindings = Bindings(entries=tuple(entries))
    found.extend(
        graph_objections(graph, result, frozen=frozen, bound=bound_nodes(kept, new_bindings))
    )
    for pin in pins:
        held = result.get(pin.node_id, {"inputs": {}})["inputs"].get(pin.key, _UNSET)
        if held is _UNSET or canonical(held) != canonical(pin.value):
            found.append(
                f"Input {pin.key} of node {pin.node_id} is pinned by the goal and the change "
                "removes or alters it; keep the pinned input."
            )
    return Restructured(
        graph=result,
        slots=tuple(kept),
        bindings=new_bindings,
        difference=difference,
        objections=tuple(dict.fromkeys(found)),
    )


_UNSET = object()


def _insert(graph: ApiWorkflow, insertion: Insertion, catalog: NodeCatalog) -> list[str]:
    consumer, key = insertion.on
    current = graph.get(consumer, {"inputs": {}})["inputs"].get(key)
    if insertion.node_id in graph:
        return [f"Node {insertion.node_id} already exists; choose an unused node id."]
    if not is_connection(current):
        return [f"Node {consumer} has no connection {key} to insert on; choose an existing one."]
    for name, value in insertion.values.items():
        if name == insertion.input or is_connection(value):
            return [
                f"Input {name} of new node {insertion.node_id} takes the connection being "
                "inserted on, not a chosen value; leave connections out of the values."
            ]
    spec = catalog.nodes.get(insertion.class_type)
    chosen = copy.deepcopy(dict(insertion.values))
    inputs: dict[str, Any] = {insertion.input: list(current), **chosen}
    for fact in spec.inputs if spec else ():
        if fact.name not in inputs and fact.default is not None:
            inputs[fact.name] = fact.default
    graph[insertion.node_id] = {"class_type": insertion.class_type, "inputs": inputs}
    graph[consumer]["inputs"][key] = [insertion.node_id, 0]
    return []


def _remove(graph: ApiWorkflow, removal: Removal, loader: str) -> list[str]:
    found: list[str] = []
    graph.pop(loader, None)
    for node_id, name in removal.bypass.items():
        source = graph.get(node_id, {"inputs": {}})["inputs"].get(name)
        if not is_connection(source):
            found.append(
                f"Node {node_id} has no connection {name} to continue through; "
                f"name an input of {node_id} that reads another node."
            )
            continue
        del graph[node_id]
        for node in graph.values():
            for input_name, value in node["inputs"].items():
                if is_connection(value) and value[0] == node_id:
                    node["inputs"][input_name] = list(source)
    return found
