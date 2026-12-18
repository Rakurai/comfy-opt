"""Inspect an accepted workflow version and prepare a proposed change to it, before any render.

A version is a target's committed files; a proposal is its uncommitted edit, as the Check hook
receives it, or an exact setting change given as data. Inspection reads only the committed files
and bytes, so an uncommitted edit is never attributed to the version. `inspect_graph` describes
any assembled graph against a catalog source and is the helper preparation reuses for the
candidate; `inspect_version` adds what only the committed files know (pins, freezes, image
bindings). Both return blockers instead of raising: unavailable resources, missing images and
failed discovery leave the version inspectable and never alter it. `prepare_change` returns the
candidate's complete difference from its base, with the objections a driver can act on. The edit
scope is the caller's grant, never read from the proposal's files, so a proposal cannot widen it.
`catalog` facts reach `InputSpec` and `NodeSpec` through the facade's single `node_info` parser.
"""

from __future__ import annotations

import copy
import hashlib
import re
import tempfile
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from comfy_opt.core.assembler import assemble_with_pins, expected_outputs, is_json_value
from comfy_opt.core.bindings import BINDINGS_FILE, Bindings, image_exists, load_bindings
from comfy_opt.core.catalog import CatalogSource, InputSpec, NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import InputSlot, PinnedInput
from comfy_opt.core.policy import POLICY_FILE, load_freezes
from comfy_opt.core.seeds import detect_seed_identities
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.workflow_inputs import (
    WORKFLOW_INPUTS_FILE,
    WorkflowInputs,
    read_declarations,
)
from comfy_opt.proposal_check import (
    UNCHECKABLE_POLICY,
    bound_nodes,
    canonical,
    committed_bytes,
    committed_path_known,
    export_parent,
    frozen_inputs,
    graph_objections,
    head_revision,
    malformed_workflow,
)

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


class SetControl(_Value):
    """An exact change: `key` of node `node_id` takes `value`. It needs no file edit."""

    node_id: str
    key: str
    value: Any


class Candidate(_Value):
    base: str
    difference: Difference
    objections: tuple[str, ...]
    blockers: tuple[Blocker, ...]

    @property
    def ready(self) -> bool:
        """Nothing objected and nothing blocks execution."""
        return not self.objections and not self.blockers


_NO_FACTS = InputSpec(name="", kind="widget")
_Pair = tuple[str, str]


@dataclass(frozen=True)
class Reference:
    """A bound reference image as `prepare_materialization` read it: the bytes whose digest the
    candidate's inputs report, so nothing is read from the checkout again."""

    slot: str
    node_id: str
    image: str
    """The image's path in the target, as bound. A run uploads it under this name."""
    content: bytes
    source: str
    """The path of the file that supplied `content`: the bound path unless a retained copy was
    selected for the slot. It is the path a grant must cover, in the original project when the
    bytes were read from there."""


@dataclass(frozen=True)
class RetainedImage:
    """A copy of a slot's image retained in the original project, selected by the engine.

    The path and the digest it was reviewed under stay together: the copy supplies the image only
    while its bytes still have `sha256`. Nothing else locates or replaces it.
    """

    path: str
    """Project-relative, below `input/`; it may differ from the bound image's path."""
    sha256: str


@dataclass(frozen=True)
class Prepared:
    """One judgement of a change and everything it was judged on, read once.

    `graph` is the exact graph `candidate` describes (files, then edits), `catalog` the one
    discovery it used (`None` when discovery failed) and `pins` the goal's pins as judged. A
    consumer that goes on to submit must use these and read none of them from the target again.
    A proposal that did not load has an empty graph and objections.
    """

    candidate: Candidate
    graph: ApiWorkflow
    catalog: NodeCatalog | None
    pins: tuple[PinnedInput, ...]
    references: tuple[Reference, ...]
    pins_file: str = WORKFLOW_INPUTS_FILE
    """The file that declares `pins`, for the objection a refused change to them names."""


@dataclass(frozen=True)
class _Committed:
    revision: str
    graph: ApiWorkflow
    pins: tuple[PinnedInput, ...]
    freezes: frozenset[_Pair]
    slots: tuple[InputSlot, ...]
    bindings: Bindings
    slots_file: str
    pins_file: str


def _committed(target: Path) -> _Committed:
    """The files of `target` at `HEAD`, with the slots and pins that version declares."""
    revision = head_revision(target)
    with tempfile.TemporaryDirectory(prefix="comfy-opt-version-") as scratch:
        base = Path(scratch)
        export_parent(target, base)
        declared = read_declarations(base)
        return _Committed(
            revision=revision,
            graph=assemble_with_pins(base, declared.pins),
            pins=declared.pins,
            freezes=frozenset((entry.node_id, entry.key) for entry in load_freezes(base)),
            slots=declared.slots,
            bindings=load_bindings(base),
            slots_file=declared.slots_file,
            pins_file=declared.pins_file,
        )


def inspect_version(target: Path, source: CatalogSource) -> Inspection:
    """The committed version of `target`, with `source`'s facts about its nodes.

    The slots and pins are those the version declares, in `workflow-inputs.yaml` or `goal.yaml`;
    neither file means none. A malformed or conflicting committed file raises.
    """
    base = _committed(target)
    inspection = inspect_graph(
        base.graph,
        source,
        revision=base.revision,
        frozen=base.freezes,
        pinned={(pin.node_id, pin.key) for pin in base.pins},
    )
    blockers, inputs, purposes, _ = _images(
        base.slots, base.bindings, _committed_finder(target)
    )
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
    return _describe(graph, _discover(graph, source), revision, frozen, pinned)


def _discover(graph: ApiWorkflow, source: CatalogSource) -> NodeCatalog | None:
    """`source`'s node definitions for `graph`; `None` when discovery failed, which says nothing
    about whether any type exists."""
    try:
        return source.node_catalog({node["class_type"] for node in graph.values()})
    except ComfyOptError:
        return None


def _describe(
    graph: ApiWorkflow,
    catalog: NodeCatalog | None,
    revision: str,
    frozen: Collection[_Pair],
    pinned: Collection[_Pair],
) -> Inspection:
    blockers: list[Blocker] = [] if catalog else [Blocker(kind="discovery_failed")]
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


_Find = Callable[[str, str], tuple[bytes, str] | None]
"""The bytes and source path of a slot's bound image (slot name, bound path), or `None`."""


def _committed_finder(
    target: Path, project: Path | None = None, retained: Mapping[str, RetainedImage] | None = None
) -> _Find:
    return lambda slot, image: _image(target, image, project, (retained or {}).get(slot))


def _working_finder(target: Path) -> _Find:
    def find(_slot: str, image: str) -> tuple[bytes, str] | None:
        content = _project_image(target, image)
        return None if content is None else (content, image)

    return find


def _images(
    slots: tuple[InputSlot, ...], bindings: Bindings, find: _Find
) -> tuple[list[Blocker], dict[str, str], dict[str, str], dict[str, tuple[bytes, str]]]:
    """Blockers for slots without a usable image, and the identity, purpose and bytes with their
    source path of the others. `find` says where each slot's image comes from."""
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
    contents: dict[str, tuple[bytes, str]] = {}
    for slot in slots:
        entry = bound.get(slot.name)
        found = None
        if entry:
            purposes[slot.name] = entry.purpose
            found = find(slot.name, entry.image)
        if found is None:
            blockers.append(Blocker(kind="missing_image", node_id=slot.node_id, slot=slot.name))
        else:
            inputs[slot.name] = hashlib.sha256(found[0]).hexdigest()
            contents[slot.name] = found
    return blockers, inputs, purposes, contents


def _image(
    target: Path, image: str, project: Path | None, retained: RetainedImage | None
) -> tuple[bytes, str] | None:
    """The bytes and source path of a slot's image, or `None` when none is usable.

    A selected retained copy is the only source then, and it must still have its reviewed digest;
    no other file takes its place. Otherwise the checkout's committed copy is, and only an image
    the candidate's base never held in Git is read from the original `project` at its bound path.
    A committed image that the checkout lost or changed is never replaced by the project's file.
    """
    if retained is not None:
        content = _project_image(project, retained.path)
        if content is None or hashlib.sha256(content).hexdigest() != retained.sha256:
            return None
        return content, retained.path
    try:
        committed = committed_bytes(target, image)
    except ComfyOptError:
        # Only Git's positive answer that the version has no such path makes the image untracked.
        # A failed read of a tracked image is a blocker, never a reason to read the project.
        if committed_path_known(target, image) is not False:
            return None
        content = _project_image(project, image)
        return None if content is None else (content, image)
    if not image_exists(target, image) or (target / image).read_bytes() != committed:
        return None  # a run uploads the checkout's file, so it must still be the committed one
    return committed, image


def _project_image(project: Path | None, image: str) -> bytes | None:
    """The bytes of a regular file of `project`'s `input/` directory, or `None`."""
    if project is None or not image_exists(project, image):
        return None
    try:
        return (project / image).read_bytes()
    except OSError:
        return None


def prepare_change(
    target: Path,
    source: CatalogSource,
    *,
    scope: Collection[str],
    platform_policy: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str] | None = None,
    base: str | None = None,
    edits: Sequence[SetControl] = (),
) -> Candidate:
    """The candidate formed by `target`'s uncommitted files and `edits`, against its `HEAD`.

    `scope` is the node ids the caller grants for edit, `platform_policy` carries the run's
    freezes, `inputs` the identities a review saw (see `Inspection.inputs`) and `base` the
    revision it reviewed. All come from the caller and are never read from the proposal, so no
    proposal widens its own permission. Both ways to propose, files or `edits`, yield the same
    difference and objections for the same change. A malformed proposal or policy is an
    objection; a malformed committed version raises. Unavailable resources and failed discovery
    are blockers: they leave the candidate reviewable. Only `source`'s discovery is contacted.
    """
    return prepare_materialization(
        target, source, scope=scope, platform_policy=platform_policy, inputs=inputs,
        base=base, edits=edits,
    ).candidate


def prepare_materialization(
    target: Path,
    source: CatalogSource,
    *,
    scope: Collection[str] | None,
    platform_policy: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str] | None = None,
    base: str | None = None,
    edits: Sequence[SetControl] = (),
    project: Path | None = None,
    retained: Mapping[str, RetainedImage] | None = None,
) -> Prepared:
    """`prepare_change` with the graph, catalog, pins and reference bytes it judged.

    The proposal's files are read once, before discovery, so what `source` does while answering
    cannot change the graph the candidate describes. A detached `target` holds only what Git
    does, so `project`, the original project, supplies a bound image the candidate's base never
    held in Git, and `retained` selects, for a slot, a project-relative copy verified by digest.
    The binding and version are always the candidate's own, and a project file is only read.
    A `scope` of `None` leaves the node grant to the caller, which compares the difference itself.
    """
    committed = _committed(target)
    found: list[str] = []
    if base is not None and base != committed.revision:
        found.append(
            f"The base {base} is stale: the committed version is now {committed.revision}. "
            "Prepare the change again."
        )
    image_blockers, current, _, contents = _images(
        committed.slots, committed.bindings, _committed_finder(target, project, retained)
    )
    if inputs is not None:
        found.extend(
            f"The input image of slot {slot} is stale: it changed since it was reviewed."
            for slot in sorted(inputs.keys() | current.keys())
            if inputs.get(slot) != current.get(slot)
        )
    judged = _judge(
        target, committed, None if scope is None else set(scope), platform_policy, edits, found
    )
    if not judged.loaded:
        unloaded = Candidate(
            base=committed.revision,
            difference=judged.difference,
            objections=judged.objections,
            blockers=tuple(image_blockers),
        )
        return Prepared(unloaded, {}, None, committed.pins, (), committed.pins_file)
    graph = judged.graph
    catalog = _discover(graph, source)
    found = list(judged.objections)
    if catalog:
        found.extend(_unfit(graph, catalog, judged.difference))
    description = _describe(graph, catalog, committed.revision, (), ())
    candidate = Candidate(
        base=committed.revision,
        difference=judged.difference,
        objections=tuple(dict.fromkeys(found)),
        blockers=(*description.blockers, *image_blockers),
    )
    references = _references(committed.slots, committed.bindings, contents)
    return Prepared(candidate, graph, catalog, committed.pins, references, committed.pins_file)


def _references(
    slots: tuple[InputSlot, ...], bindings: Bindings, contents: Mapping[str, tuple[bytes, str]]
) -> tuple[Reference, ...]:
    entries = {entry.slot: entry.image for entry in bindings.entries}
    return tuple(
        Reference(slot.name, slot.node_id, entries[slot.name], *contents[slot.name])
        for slot in slots
        if slot.name in contents
    )


@dataclass(frozen=True)
class Working:
    """The files of a directory judged as they stand, when no committed version is selected.

    Nothing changed, so there is no difference. `graph`, `catalog`, `pins` and `references` are as
    in `Prepared`; `objections` and `blockers` are what stops an execution of the files.
    """

    graph: ApiWorkflow
    catalog: NodeCatalog | None
    pins: tuple[PinnedInput, ...]
    references: tuple[Reference, ...]
    objections: tuple[str, ...]
    blockers: tuple[Blocker, ...]


def prepare_working_files(target: Path, source: CatalogSource) -> Working:
    """Judge `target`'s files as they stand, reading no Git object: a fresh import with no commit
    is as valid as any version. A bound image is the regular file of `target`'s `input/` directory.
    A malformed file is an objection. Only `source`'s discovery is contacted, once."""
    try:
        declared = read_declarations(target)
        graph = assemble_with_pins(target, declared.pins)
        bindings = load_bindings(target)
    except ComfyOptError as error:
        return Working({}, None, (), (), (malformed_workflow(error),), ())
    image_blockers, _, _, contents = _images(declared.slots, bindings, _working_finder(target))
    catalog = _discover(graph, source)
    found = [*_dangling(graph), *_negative_slots(graph)]
    blockers = (*_describe(graph, catalog, "", (), ()).blockers, *image_blockers)
    references = _references(declared.slots, bindings, contents)
    return Working(graph, catalog, declared.pins, references, tuple(dict.fromkeys(found)), blockers)


@dataclass(frozen=True)
class Judged:
    """What the files, the edits and the caller's grant alone show about a proposal: everything
    in the preparation that needs no catalog. A proposal that did not load has an empty graph,
    no difference and `loaded` false."""

    graph: ApiWorkflow
    pins: tuple[PinnedInput, ...]
    difference: Difference
    objections: tuple[str, ...]
    loaded: bool


def judge_files(
    target: Path,
    *,
    scope: Collection[str] | None = None,
    platform_policy: Mapping[str, Any] | None = None,
    edits: Sequence[SetControl] = (),
) -> Judged:
    """The offline half of `prepare_materialization`, with no discovery and no service call.

    It is the same judgement the preparation then completes with the catalog, so a literal edit
    and a file proposal meet the same pins, freezes, bindings, scope and links. `scope` of `None`
    leaves the grant to the caller's later preparation.
    """
    committed = _committed(target)
    return _judge(
        target, committed, None if scope is None else set(scope), platform_policy, edits, []
    )


def _judge(
    target: Path,
    committed: _Committed,
    scope: Collection[str] | None,
    platform_policy: Mapping[str, Any] | None,
    edits: Sequence[SetControl],
    found: list[str],
) -> Judged:
    """Judge the proposal in `target` and `edits`, adding to the objections already in `found`."""
    found.extend(_changed_permission_files(target))
    try:
        supplied = frozen_inputs(platform_policy)
    except ValidationError:
        supplied = ()
        found.append(UNCHECKABLE_POLICY)
    # The committed freezes always hold: a weaker or missing caller policy cannot lift them.
    frozen = tuple(dict.fromkeys((*sorted(committed.freezes), *supplied)))
    try:
        graph, declared = _proposed(target)
    except ComfyOptError as error:
        found.append(malformed_workflow(error))
        nothing = Difference(nodes=(), controls=(), links=(), preserved_links=())
        return Judged({}, committed.pins, nothing, tuple(found), False)
    found.extend(_changed_declarations(committed, declared))
    found.extend(
        _apply_edits(
            graph, edits, {(pin.node_id, pin.key) for pin in committed.pins}, committed.pins_file
        )
    )
    difference = _difference(committed.graph, graph)
    if scope is not None:
        found.extend(_scope_objections(difference, scope))
    found.extend(
        graph_objections(
            committed.graph,
            graph,
            frozen=frozen,
            bound=bound_nodes(committed.slots, committed.bindings),
        )
    )
    found.extend(_dangling(graph))
    found.extend(_negative_slots(graph))
    return Judged(graph, committed.pins, difference, tuple(found), True)


def _proposed(target: Path) -> tuple[ApiWorkflow, WorkflowInputs]:
    declared = read_declarations(target)
    return assemble_with_pins(target, declared.pins), declared


def _changed_declarations(committed: _Committed, declared: WorkflowInputs) -> list[str]:
    """Objections to a proposal that rewrites the declared pins or input slots, or moves them to
    another file: they state what a run holds fixed and what a reference image feeds, so no edit
    grant covers them. Each objection names the file that declares them in the committed version
    and the file the proposal declares them in, when it is another."""
    found: list[str] = []
    kinds = (
        ("pinned inputs", "state what a run holds fixed",
         committed.pins, committed.pins_file, declared.pins, declared.pins_file),
        ("input slots", "define what a reference image feeds",
         committed.slots, committed.slots_file, declared.slots, declared.slots_file),
    )  # fmt: skip
    for kind, role, was, was_file, now, now_file in kinds:
        if now != was:
            files = list(dict.fromkeys(file for file, values in ((was_file, was), (now_file, now))
                                       if values))
            found.append(
                f"The {kind} in {' and '.join(files)} {role} and are not part of a proposal; "
                f"restore them in {was_file}."
            )
        elif was and now_file != was_file:
            found.append(
                f"The {kind} moved from {was_file} to {now_file}; they are not part of a "
                f"proposal, so restore them in {was_file}."
            )
    return found


def _changed_permission_files(target: Path) -> list[str]:
    """Objections to an edit of the files that bind images, freeze inputs or declare slots and
    pins. Each is compared byte for byte with the committed version, so a comment, an addition or
    a removal counts as an edit."""
    found: list[str] = []
    for name, role in (
        (BINDINGS_FILE, "states what a run may change"),
        (POLICY_FILE, "states what a run may change"),
        (WORKFLOW_INPUTS_FILE, "declares what a run holds fixed and what a reference image feeds"),
    ):
        try:
            committed: bytes | None = committed_bytes(target, name)
        except ComfyOptError:
            committed = None
        path = target / name
        current = path.read_bytes() if path.is_file() else None
        if committed != current:
            found.append(f"{name} {role} and is not part of a proposal; restore it.")
    return found


def _apply_edits(
    graph: ApiWorkflow, edits: Sequence[SetControl], pinned: Collection[_Pair], pins_file: str
) -> list[str]:
    """Set each edit on `graph` as a surface value would be. A pin has the last word: a request
    for another value is an objection and the pin keeps its value; the same value is no change."""
    found: list[str] = []
    for edit in edits:
        where = f"input {_safe(edit.key)} of node {_safe(edit.node_id)}"
        node = graph.get(edit.node_id)
        if node is None:
            found.append(f"The edit of {where} names a missing node.")
        elif edit.key not in node["inputs"] or is_connection(node["inputs"][edit.key]):
            found.append(f"The {where} is not a value input the node has.")
        elif not is_json_value(edit.value):
            found.append(f"The edit of {where} holds a value that is not json data.")
        elif (edit.node_id, edit.key) not in pinned:
            node["inputs"][edit.key] = copy.deepcopy(edit.value)
        elif _differs(node["inputs"][edit.key], edit.value):
            found.append(
                f"The {where} is pinned in {pins_file}, so the edit is refused and the pin "
                f"keeps its value. Drop the edit, or change the pin in {pins_file}."
            )
    return found


_ABSENT = object()
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def _safe(name: Any) -> str:
    """A node id, input name or class a proposal wrote, when it is a short plain identifier. Any
    other text could carry prose or a secret into feedback, so a fixed fallback stands for it."""
    return name if isinstance(name, str) and _IDENTIFIER.fullmatch(name) else "(unreadable name)"


def _difference(before: ApiWorkflow, after: ApiWorkflow) -> Difference:
    nodes: list[NodeChange] = []
    controls: list[ControlChange] = []
    links: list[LinkChange] = []
    preserved: list[Edge] = []
    for node_id in dict.fromkeys((*before, *after)):
        old, new = before.get(node_id), after.get(node_id)
        old_class = old["class_type"] if old else None
        new_class = new["class_type"] if new else None
        if old_class != new_class:
            kind: ChangeKind = "added" if old is None else "removed" if new is None else "changed"
            nodes.append(NodeChange(node_id=node_id, kind=kind, before=old_class, after=new_class))
        old_inputs = old["inputs"] if old else {}
        new_inputs = new["inputs"] if new else {}
        for key in dict.fromkeys((*old_inputs, *new_inputs)):
            old_value = _value(old_inputs.get(key, _ABSENT))
            new_value = _value(new_inputs.get(key, _ABSENT))
            if _differs(old_value, new_value):
                controls.append(
                    ControlChange(
                        node_id=node_id,
                        key=key,
                        kind=_kind(old_value is _ABSENT, new_value is _ABSENT),
                        before=None if old_value is _ABSENT else old_value,
                        after=None if new_value is _ABSENT else new_value,
                    )
                )
            old_edge = _edge(node_id, key, old_inputs.get(key))
            new_edge = _edge(node_id, key, new_inputs.get(key))
            if old_edge and old_edge == new_edge:
                preserved.append(old_edge)
            elif old_edge or new_edge:
                links.append(
                    LinkChange(
                        node_id=node_id,
                        key=key,
                        kind=_kind(old_edge is None, new_edge is None),
                        before=old_edge,
                        after=new_edge,
                    )
                )
    return Difference(
        nodes=tuple(nodes),
        controls=tuple(controls),
        links=tuple(links),
        preserved_links=tuple(preserved),
    )


def _differs(old: Any, new: Any) -> bool:
    if old is _ABSENT or new is _ABSENT:
        return old is not new
    return canonical(old) != canonical(new)


def _value(raw: Any) -> Any:
    """`raw` when it is a value input, `_ABSENT` when it is absent or a connection."""
    return _ABSENT if raw is _ABSENT or is_connection(raw) else raw


def _edge(node_id: str, key: str, raw: Any) -> Edge | None:
    if not is_connection(raw):
        return None
    return Edge(node_id=node_id, key=key, source_node=raw[0], source_slot=raw[1])


def _kind(was_absent: bool, is_absent: bool) -> ChangeKind:
    return "added" if was_absent else "removed" if is_absent else "changed"


def _scope_objections(difference: Difference, scope: Collection[str]) -> list[str]:
    """One objection per out-of-scope node edit, and per input of a node not already named."""
    found: list[str] = []
    named: set[str] = set()
    for node in difference.nodes:
        if node.node_id not in scope and node.node_id not in named:
            named.add(node.node_id)
            found.append(
                f"Node {_safe(node.node_id)} is outside the granted edit scope, so it cannot be "
                "added, removed or given another class."
            )
    inputs: tuple[ControlChange | LinkChange, ...] = (*difference.controls, *difference.links)
    for change in inputs:
        if change.node_id not in scope and change.node_id not in named:
            found.append(
                f"Input {_safe(change.key)} of node {_safe(change.node_id)} is outside the "
                "granted edit scope."
            )
    return found


def _negative_slots(graph: ApiWorkflow) -> list[str]:
    """A link reads an output by its position, which cannot be negative whatever the catalog."""
    return [
        f"Input {_safe(key)} of node {_safe(node_id)} reads output {value[1]} of node "
        f"{_safe(value[0])}, which no node has."
        for node_id, node in graph.items()
        for key, value in node["inputs"].items()
        if is_connection(value) and value[1] < 0
    ]


def _dangling(graph: ApiWorkflow) -> list[str]:
    return [
        f"Input {_safe(key)} of node {_safe(node_id)} reads missing node {_safe(value[0])}."
        for node_id, node in graph.items()
        for key, value in node["inputs"].items()
        if is_connection(value) and value[0] not in graph
    ]


def _unfit(graph: ApiWorkflow, catalog: NodeCatalog, difference: Difference) -> list[str]:
    """Objections the catalog supports to the changed part of `graph`: classes it lacks, inputs
    its class does not declare or requires, values of the wrong type or range, and links of the
    wrong port type. A node whose class changed is judged on every input, any other node on the
    inputs that changed."""
    found: list[str] = []
    reclassed = {change.node_id for change in difference.nodes}
    changes: tuple[ControlChange | LinkChange, ...] = (*difference.controls, *difference.links)
    edited = {change.node_id for change in changes}
    changed_values = {
        (c.node_id, c.key) for c in difference.controls if c.kind != "removed"
    }
    changed_links = {(c.node_id, c.key) for c in difference.links}
    for node_id, node in graph.items():
        spec = catalog.nodes.get(node["class_type"])
        if spec is None:
            found.append(
                f"Node {_safe(node_id)} has class {_safe(node['class_type'])}, "
                "which is not installed."
            )
            continue
        facts = {fact.name: fact for fact in spec.inputs}
        if node_id in reclassed or node_id in edited:
            found.extend(
                f"Input {_safe(fact.name)} of node {_safe(node_id)} is required by class "
                f"{_safe(node['class_type'])} and is missing."
                for fact in spec.inputs
                if fact.required and fact.name not in node["inputs"]
            )
        for key, value in node["inputs"].items():
            link = is_connection(value)
            if link:
                judged = (node_id, key) in changed_links or node_id in reclassed or (
                    value[0] in reclassed
                )
            else:
                judged = (node_id, key) in changed_values or node_id in reclassed
            if not judged:
                continue
            fact = facts.get(key)
            if fact is None:
                found.append(
                    f"Input {_safe(key)} of node {_safe(node_id)}: class "
                    f"{_safe(node['class_type'])} declares no such input."
                )
            elif link:
                found.extend(_port(graph, catalog, node_id, key, value, fact.type))
            elif fact.kind == "link":
                found.append(
                    f"Input {_safe(key)} of node {_safe(node_id)} takes a connection of type "
                    f"{fact.type}, not a value."
                )
            elif not _real_type(value, fact):
                found.append(
                    f"Input {_safe(key)} of node {_safe(node_id)} is not a {fact.type} value, "
                    "which ComfyUI declares for it."
                )
            elif _outside(value, fact):
                found.append(
                    f"Input {_safe(key)} of node {_safe(node_id)} is outside the range ComfyUI "
                    "declares for it."
                )
    return found


def _real_type(value: Any, fact: InputSpec) -> bool:
    """Whether `value` is of the type the catalog declares: a choice is text, and the scalar
    types are real; other types are not judged. Which choices exist is a resource question."""
    if fact.choices is not None:
        return isinstance(value, str)
    match fact.type:
        case "INT":
            return isinstance(value, int) and not isinstance(value, bool)
        case "FLOAT":
            return isinstance(value, int | float) and not isinstance(value, bool)
        case "BOOLEAN":
            return isinstance(value, bool)
        case "STRING":
            return isinstance(value, str)
        case _:
            return True


def _outside(value: Any, fact: InputSpec) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    below = fact.minimum is not None and value < fact.minimum
    above = fact.maximum is not None and value > fact.maximum
    return below or above


def _port(
    graph: ApiWorkflow,
    catalog: NodeCatalog,
    node_id: str,
    key: str,
    value: list[Any],
    expected: str | None,
) -> list[str]:
    producer = graph.get(value[0])
    spec = catalog.nodes.get(producer["class_type"]) if producer else None
    if spec is None:
        return []
    if value[1] < 0:
        return []  # `_negative_slots` has objected
    if value[1] >= len(spec.outputs):
        return [
            f"Input {_safe(key)} of node {_safe(node_id)} reads output {value[1]} of node "
            f"{_safe(value[0])}, which class {spec.class_type} lacks."
        ]
    actual = spec.outputs[value[1]]
    if expected is None or expected == actual:
        return []
    return [
        f"Input {_safe(key)} of node {_safe(node_id)} takes {expected} but node "
        f"{_safe(value[0])} outputs {actual} there."
    ]
