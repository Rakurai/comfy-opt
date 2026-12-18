"""Write an exact control change into the surface files of a candidate checkout.

The caller supplies the checkout: a detached, disposable copy of the project's committed version,
and owns its creation, its Git difference and its cleanup. This module only writes the files, so
the change reads the same whether it came as data or as an SDK's file edit.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.change import SetControl, judge_files
from comfy_opt.core.assembler import assemble_with_pins
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.template import SURFACES_DIR
from comfy_opt.core.yaml_mapping import read_mapping
from comfy_opt.proposal_check import canonical


def write_change(
    checkout: Path,
    *,
    scope: Collection[str] | None = None,
    platform_policy: Mapping[str, Any] | None = None,
    edits: Sequence[SetControl] = (),
) -> tuple[str, ...]:
    """Write `edits` to `checkout`'s files and return the objections to them, before any discovery.

    The judgement is `judge_files`, the offline half of the preparation, so a literal edit meets
    the same scope, policy, pins, freezes and bindings as a file proposal. What only the catalog
    can judge (a range, a type, an installed class) is left to preparing the written checkout.
    `scope` is an optional constraint of the caller, and the preparation enforces the grant
    independently. When anything objects, or a changed input has no supported scalar entry in a
    surface file, no file is touched. Only a requested setting that differs from the checkout's
    effective value, pins included, is written, including one that restores the committed value,
    where the last surface file naming it wins and replacing only that scalar's text. A request
    that agrees with a pin leaves the editable value alone. Other changes already in the checkout,
    and everything around the edit, stay as written.
    """
    judged = judge_files(checkout, scope=scope, platform_policy=platform_policy, edits=edits)
    if judged.objections or not edits:
        return judged.objections
    documents: dict[Path, dict[Any, Any]] = {}
    for path in sorted((checkout / SURFACES_DIR).glob("*.yaml")):
        documents[path] = dict(
            read_mapping(path, "invalid_template", f"{SURFACES_DIR}/{path.name}")
        )
    owners: dict[tuple[str, str], tuple[Path, Any]] = {}
    for path, document in documents.items():  # sorted, so the last owner wins as in assembly
        for raw_id, values in document.items():
            for name in values:
                owners[(str(raw_id), str(name))] = (path, values[name])
    requested = {(edit.node_id, edit.key): edit.value for edit in edits}  # the last request wins
    differing = {(c.node_id, c.key) for c in judged.difference.controls}
    missing = [pair for pair in requested if pair not in owners and pair in differing]
    if missing:
        return tuple(
            f"Input {key} of node {node_id} is in no surface file, so it cannot be changed there."
            for node_id, key in missing
        )
    current = assemble_with_pins(checkout, judged.pins)  # effective now, pins on top
    changed = [
        (node_id, key, value) for (node_id, key), value in requested.items()
        if (node_id, key) in owners
        and canonical(current.get(node_id, {}).get("inputs", {}).get(key)) != canonical(value)
    ]
    by_file: dict[Path, list[tuple[str, str, Any]]] = {}
    for node_id, key, value in changed:
        by_file.setdefault(owners[(node_id, key)][0], []).append((node_id, key, value))
    rewritten: dict[Path, str] = {}
    for path, file_edits in sorted(by_file.items()):
        text = _replace_scalars(path, documents[path], file_edits)
        if isinstance(text, str):
            rewritten[path] = text
        else:
            return text
    for path, text in rewritten.items():  # every edit is supported, so nothing is half-written
        path.write_bytes(text.encode("utf-8"))
    if assemble_with_pins(checkout, judged.pins) != judged.graph:
        raise ComfyOptError(
            "internal_error", "the written surface files do not assemble to the prepared graph"
        )
    return ()


def _replace_scalars(
    path: Path, document: Mapping[Any, Any], edits: Sequence[tuple[str, str, Any]]
) -> str | tuple[str, ...]:
    """The file's text with each edited scalar replaced in place, or the reasons it cannot be.

    Only the characters of each existing scalar change, so comments, quoting elsewhere, ordering
    and unrelated entries stay as written. Anything but a plain or quoted scalar replaced by a
    scalar is unsupported, and so is an edit that would not read back as exactly the requested
    change (an anchor or alias, for example).
    """
    name = f"{SURFACES_DIR}/{path.name}"
    text = path.read_bytes().decode("utf-8")
    loader = yaml.SafeLoader(text)
    try:
        root = loader.get_single_node()
        spans: list[tuple[int, int, str]] = []
        expected = {k: dict(v) for k, v in document.items()}
        for node_id, key, value in edits:
            node = _value_node(loader, root, node_id, key)
            if (
                node is None
                or node.style in ("|", ">")
                or not isinstance(value, bool | int | float | str | None)
            ):
                return (f"Input {key} of node {node_id} in {name} is not a plain scalar to "
                        "replace, so it cannot be edited there.",)
            rendered = yaml.safe_dump(value, allow_unicode=True, width=2**31).removesuffix("...\n")
            spans.append((node.start_mark.index, node.end_mark.index, rendered.rstrip("\n")))
            for raw_id in expected:
                if str(raw_id) == node_id:
                    for raw_key in expected[raw_id]:
                        if str(raw_key) == key:
                            expected[raw_id][raw_key] = value
    finally:
        loader.dispose()
    for start, end, rendered in sorted(spans, reverse=True):
        text = text[:start] + rendered + text[end:]
    try:
        if yaml.safe_load(text) != expected:
            raise ValueError
    except (yaml.YAMLError, ValueError):
        return (f"The edit to {name} would not read back as exactly the requested change, "
                "so it cannot be written there.",)
    return text


def _value_node(loader: yaml.SafeLoader, root: Any, node_id: str, key: str) -> Any:
    """The scalar node holding `key` of `node_id` (the last such entry), or None."""
    found = None
    if not isinstance(root, yaml.MappingNode):
        return None
    for id_node, values in root.value:
        if str(loader.construct_object(id_node, deep=True)) != node_id:
            continue
        if not isinstance(values, yaml.MappingNode):
            continue
        for key_node, value_node in values.value:
            if str(loader.construct_object(key_node, deep=True)) == key:
                found = value_node
    return found if isinstance(found, yaml.ScalarNode) else None
