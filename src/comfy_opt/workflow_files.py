"""Write a reviewed workflow version into a supplied checkout as its domain files, offline.

The caller supplies the checkout (a disposable copy, empty or holding a stored version) and owns
its creation, its Git difference and its cleanup. `write_workflow` reads the checkout's own
effective graph, declarations, bindings and freezes with the ordinary readers and judges the change
from that base to the version with the protections the in-memory edits use, whatever base the
caller reviewed against. When anything objects, no file is touched.

A write keeps what the base holds. A node the change leaves alone keeps its `template.json` entry
as written, so a surface override or a pin is never flattened into the template; a removed node
leaves no surface entry; a node or value the change adds is written to the template and to a
surface file, where the scalar edit finds it. Slots and pins live in `workflow-inputs.yaml`, the
only declaration source for a constructed workflow, so a checkout whose `goal.yaml` declares either
is refused. `goal.yaml`, `clo/policy.yaml` and the image files are never written.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.construction import Draft, Restructured, judge
from comfy_opt.core.assembler import assemble_target, assemble_with_pins
from comfy_opt.core.bindings import (
    BINDINGS_FILE,
    IMAGE_LOADER_CLASSES,
    Bindings,
    load_bindings,
    parse_bindings,
)
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import GOAL_FILE, InputSlot
from comfy_opt.core.policy import load_freezes
from comfy_opt.core.template import SURFACES_DIR, TEMPLATE_FILE, read_template
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.core.workflow_inputs import (
    WORKFLOW_INPUTS_FILE,
    WorkflowInputs,
    read_declarations,
)
from comfy_opt.core.yaml_mapping import read_mapping
from comfy_opt.proposal_check import canonical

_NEW_SURFACE = f"{SURFACES_DIR}/workflow.yaml"
"""The surface file that takes the values a write adds or changes."""


def write_workflow(
    checkout: Path,
    version: Draft | Restructured,
    *,
    scope: Collection[str],
    catalog: NodeCatalog,
    bindings: Bindings | None = None,
) -> tuple[str, ...]:
    """Write `version` into `checkout` and return the objections to it; none means it was written.

    `scope` is the caller's node-id grant. A draft's `bindings` replace the checkout's, and none
    keeps the stored ones for the slots the draft declares. A restructured version carries its own
    bindings. Any objection, including one the version already carries, leaves every file as it
    was.
    """
    declared = read_declarations(checkout)
    if GOAL_FILE in (declared.slots_file, declared.pins_file):
        return (
            f"{GOAL_FILE} declares input slots or pinned inputs, and the writer keeps them in "
            f"{WORKFLOW_INPUTS_FILE} and never edits {GOAL_FILE}; move the declarations out of it.",
        )
    stored = (checkout / TEMPLATE_FILE).exists()
    held = read_template(checkout) if stored else {}
    before = assemble_with_pins(checkout, declared.pins) if stored else {}
    base = load_bindings(checkout)

    found, graph, slots, wanted = _unpack(version, bindings, base)
    names = {slot.name for slot in slots}
    found.extend(_binding_objections(wanted, slots, declared.slots, base, set(scope)))
    found.extend(
        f"Slot {slot.name} reads node {slot.node_id}, which the version lacks; "
        "declare a node it has."
        for slot in slots
        if slot.node_id not in graph
    )
    judged_bindings = Bindings(
        entries=(*wanted.entries, *(e for e in base.entries if e.slot not in _slots_of(wanted)))
    )
    _, judged = judge(
        _awaiting_images(before, declared.slots),
        _awaiting_images(graph, slots),
        kept=[slot for slot in slots if slot.node_id in before],  # a new node has no image to guard
        bindings=judged_bindings,
        catalog=catalog,
        scope=scope,
        pins=declared.pins,
        frozen={(entry.node_id, entry.key) for entry in load_freezes(checkout)},
    )
    found.extend(judged)
    if found:
        return tuple(dict.fromkeys(found))

    kept_bindings = Bindings(entries=tuple(e for e in wanted.entries if e.slot in names))
    files = _files(checkout, graph, before, held, slots, declared, kept_bindings, base)
    for path, text in files.items():
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if assemble_target(checkout) != graph:
        raise ComfyOptError(
            "internal_error", "the written workflow files do not assemble to the version"
        )
    return ()


def _awaiting_images(graph: ApiWorkflow, slots: tuple[InputSlot, ...]) -> ApiWorkflow:
    """`graph` with an empty image on each slot loader that has none yet. An image not yet supplied
    is a `missing_image` blocker of the version, not a catalog objection to writing it."""
    padded = copy.deepcopy(graph)
    for slot in slots:
        node = padded.get(slot.node_id)
        if node and node["class_type"] in IMAGE_LOADER_CLASSES:
            node["inputs"].setdefault("image", "")
    return padded


def _slots_of(bindings: Bindings) -> set[str]:
    return {entry.slot for entry in bindings.entries}


def _unpack(
    version: Draft | Restructured, supplied: Bindings | None, base: Bindings
) -> tuple[list[str], ApiWorkflow, tuple[InputSlot, ...], Bindings]:
    """The version's own objections, graph and slots, and the bindings it asks the files to hold."""
    if isinstance(version, Restructured):
        found = list(version.objections)
        if supplied is not None:
            found.append(
                "Bindings supplied beside a restructured version are not written; "
                "carry them on the version."
            )
        return found, version.graph, version.slots, version.bindings
    found = [
        f"{o.operation or 'The draft'}{f' input {o.input}' if o.input else ''}: {o.message}"
        for o in version.objections
    ]
    found.extend(
        f"Input {u.input} of {u.operation} has no value and no default; choose one."
        for u in version.unresolved
    )
    names = {slot.name for slot in version.slots}
    if supplied is not None:
        return found, version.graph, version.slots, supplied
    stored = Bindings(entries=tuple(e for e in base.entries if e.slot in names))
    return found, version.graph, version.slots, stored


def _binding_objections(
    wanted: Bindings,
    slots: tuple[InputSlot, ...],
    declared: tuple[InputSlot, ...],
    base: Bindings,
    scope: set[str],
) -> list[str]:
    """What the bindings break: the rules `parse_bindings` applies, a slot the version does not
    declare, and a slot whose declaration or binding changes, is renamed or is dropped while its
    loader node, as declared before or after, lies outside the grant."""
    found: list[str] = []
    document = {
        "bindings": [
            {"slot": e.slot, "image": e.image, "purpose": e.purpose} for e in wanted.entries
        ]
    }
    try:
        parse_bindings(document)
    except ComfyOptError as error:
        found.append(error.message)
    for entry in wanted.entries:
        if entry.slot not in {slot.name for slot in slots}:
            found.append(f"Binding names slot {entry.slot}, which the version does not declare.")
    old_slots = {slot.name: slot for slot in declared}
    new_slots = {slot.name: slot for slot in slots}
    before = {e.slot: e for e in base.entries}
    after = {e.slot: e for e in wanted.entries}
    for name in dict.fromkeys((*old_slots, *new_slots, *before, *after)):
        changes = [
            kind
            for kind, differs in (
                ("declaration", old_slots.get(name) != new_slots.get(name)),
                ("binding", before.get(name) != after.get(name)),
            )
            if differs
        ]
        nodes = {s.node_id for s in (old_slots.get(name), new_slots.get(name)) if s}
        found.extend(
            f"The {' and '.join(changes)} of slot {name} changes, and its node {node_id} is "
            "outside the granted edit scope."
            for node_id in sorted(nodes - scope)
            if changes
        )
    return found


def _files(
    checkout: Path,
    graph: ApiWorkflow,
    before: ApiWorkflow,
    held: ApiWorkflow,
    slots: tuple[InputSlot, ...],
    declared: WorkflowInputs,
    bindings: Bindings,
    base: Bindings,
) -> dict[Path, str | None]:
    """Each file to write (its text) or delete (`None`), computed before any is touched."""
    template, changed = _template(graph, before, held)
    files: dict[Path, str | None] = {}
    if template != held or not (checkout / TEMPLATE_FILE).exists():
        files[checkout / TEMPLATE_FILE] = json.dumps(template, indent=2) + "\n"
    files.update(_surfaces(checkout, template, changed))
    if slots != declared.slots:
        document: dict[str, Any] = {"input_slots": [slot.model_dump() for slot in slots]}
        if declared.pins:
            document["pinned_inputs"] = [pin.model_dump() for pin in declared.pins]
        files[checkout / WORKFLOW_INPUTS_FILE] = _dump(document)
    if bindings.entries != base.entries:
        entries = [entry.model_dump() for entry in bindings.entries]
        files[checkout / BINDINGS_FILE] = _dump({"bindings": entries})
    return files


def _template(
    graph: ApiWorkflow, before: ApiWorkflow, held: ApiWorkflow
) -> tuple[ApiWorkflow, dict[str, dict[str, Any]]]:
    """The template for `graph` and, by node, the inputs it sets that the base's did not.

    A node unchanged in effect keeps its template entry as written. A node of the same class keeps
    the template's value for each input whose effective value is unchanged and takes the version's
    for the others. Any other node is new and takes the version's.
    """
    template: ApiWorkflow = {}
    changed: dict[str, dict[str, Any]] = {}
    for node_id, node in graph.items():
        kept, effective = held.get(node_id), before.get(node_id)
        if kept is not None and effective == node:
            template[node_id] = kept
            continue
        reuse = (
            kept
            if kept is not None
            and effective is not None
            and effective["class_type"] == node["class_type"]
            else None
        )
        inputs: dict[str, Any] = {}
        for key, value in node["inputs"].items():
            if effective and reuse and _unchanged(effective, reuse, key, value):
                inputs[key] = reuse["inputs"][key]
            else:
                inputs[key] = value
                changed.setdefault(node_id, {})[key] = value
        template[node_id] = {**(reuse or node), "inputs": inputs}
    return template, changed


def _unchanged(effective: Any, kept: Any, key: str, value: Any) -> bool:
    return (
        key in effective["inputs"]
        and key in kept["inputs"]
        and canonical(effective["inputs"][key]) == canonical(value)
    )


def _surfaces(
    checkout: Path, template: ApiWorkflow, changed: Mapping[str, Mapping[str, Any]]
) -> dict[Path, str | None]:
    """The surface files after dropping every entry that names a node or input the template no
    longer has as a value, or one this write sets, and adding the values this write sets."""
    surfaces = checkout / SURFACES_DIR
    documents: dict[Path, dict[str, dict[str, Any]]] = {}
    for path in sorted(surfaces.glob("*.yaml")):
        raw = read_mapping(path, "invalid_template", f"{SURFACES_DIR}/{path.name}")
        documents[path] = {
            str(node_id): {str(key): value for key, value in values.items()}
            for node_id, values in raw.items()
        }
    target = checkout / _NEW_SURFACE
    documents.setdefault(target, {})
    written: dict[Path, str | None] = {}
    for path, document in documents.items():
        kept = {
            node_id: {
                key: value
                for key, value in values.items()
                if _is_value(template, node_id, key) and key not in changed.get(node_id, {})
            }
            for node_id, values in document.items()
        }
        kept = {node_id: values for node_id, values in kept.items() if values}
        if path == target:
            for node_id, values in changed.items():
                added = {k: v for k, v in values.items() if not is_connection(v)}
                if added:
                    kept.setdefault(node_id, {}).update(added)
        if kept == document:
            continue
        written[path] = _dump(kept) if kept else None
    return written


def _is_value(template: ApiWorkflow, node_id: str, key: str) -> bool:
    node = template.get(node_id)
    return node is not None and key in node["inputs"] and not is_connection(node["inputs"][key])


def _dump(document: Mapping[str, Any]) -> str:
    return yaml.safe_dump(dict(document), sort_keys=False, allow_unicode=True)
