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

from comfy_opt.change import Candidate, SetControl, prepare_materialization
from comfy_opt.core.assembler import assemble_with_pins
from comfy_opt.core.catalog import CatalogSource
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.template import SURFACES_DIR
from comfy_opt.core.yaml_mapping import read_mapping


def write_change(
    checkout: Path,
    source: CatalogSource,
    *,
    scope: Collection[str],
    platform_policy: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str] | None = None,
    base: str | None = None,
    edits: Sequence[SetControl] = (),
) -> Candidate:
    """Prepare `edits` against `checkout` and write the resulting control changes to its files.

    Preparation is `prepare_materialization`, with the same scope, policy, pins and freezes as a
    file proposal. When it objects, or a changed input has no surface file entry to change, no file
    is touched and the candidate carries the objection. Each changed setting is written where the
    last surface file naming it wins, so the written files assemble to the prepared graph; other
    entries stay as they are.
    """
    prepared = prepare_materialization(
        checkout, source, scope=scope, platform_policy=platform_policy, inputs=inputs,
        base=base, edits=edits,
    )
    candidate = prepared.candidate
    if candidate.objections or not candidate.difference.controls:
        return candidate
    documents: dict[Path, dict[Any, Any]] = {}
    for path in sorted((checkout / SURFACES_DIR).glob("*.yaml")):
        documents[path] = dict(
            read_mapping(path, "invalid_template", f"{SURFACES_DIR}/{path.name}")
        )
    owners: dict[tuple[str, str], Path] = {}
    for path, document in documents.items():  # sorted, so the last owner wins as in assembly
        for raw_id, values in document.items():
            for name in values:
                owners[(str(raw_id), str(name))] = path
    changed = [(c.node_id, c.key, c.after) for c in candidate.difference.controls]
    missing = [(node_id, key) for node_id, key, _ in changed if (node_id, key) not in owners]
    if missing:
        notes = tuple(
            f"Input {key} of node {node_id} is in no surface file, so it cannot be changed there."
            for node_id, key in missing
        )
        return candidate.model_copy(update={"objections": (*candidate.objections, *notes)})
    touched: set[Path] = set()
    for node_id, key, value in changed:
        path = owners[(node_id, key)]
        values = next(v for raw, v in documents[path].items() if str(raw) == node_id)
        values[next(name for name in values if str(name) == key)] = value
        touched.add(path)
    for path in sorted(touched):
        path.write_text(yaml.safe_dump(documents[path], sort_keys=False, allow_unicode=True))
    if assemble_with_pins(checkout, prepared.pins) != prepared.graph:
        raise ComfyOptError(
            "internal_error", "the written surface files do not assemble to the prepared graph"
        )
    return candidate
