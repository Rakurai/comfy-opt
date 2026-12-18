"""The gate between an approved change and its submission: grant, recheck and exact graph.

`approve` records a person's or a scripted search's grant for one reviewed candidate. The grant's
scope, inputs, seeds, counts and budget come from the caller and are never read from the
candidate, so readiness alone authorizes nothing. `materialize` is the only way to a submittable
graph: it compares what is presented now with the grant, prepares the change again against the
files and bytes as they are now, and returns the exact graph with the approved seeds and the
reference images still to upload. Files, images and the node catalog are each read once, in that
preparation: what is returned is what was judged, whatever changes on disk or during discovery
afterwards. It touches no service but catalog discovery and writes nothing, so a refusal means
nothing was submitted. Operation, iteration and attempt identities are
provisional and the grant covers one replica. Dispatch and recovery are not here.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from comfy_opt.change import (
    Blocker,
    Candidate,
    Difference,
    Prepared,
    SetControl,
    prepare_materialization,
)
from comfy_opt.core.assembler import expected_outputs, wire_references
from comfy_opt.core.catalog import CatalogSource
from comfy_opt.core.seeds import detect_seed_inputs
from comfy_opt.core.workflow_format import ApiWorkflow

REPLICAS = 1
"""The replicas one grant covers."""


class Refusal(Exception):
    """Nothing was submitted: `objections` say why, in words a person or a search can act on."""

    def __init__(self, *objections: str) -> None:
        super().__init__("; ".join(objections))
        self.objections = objections


@dataclass(frozen=True)
class Approval:
    """What the caller granted. Each field is checked again when the grant is used."""

    operation_id: str
    iteration_id: str
    attempt_id: str
    base: str
    candidate: str
    """Digest of the reviewed candidate's complete difference."""
    scope: tuple[str, ...]
    inputs: Mapping[str, str]
    seeds: tuple[Mapping[str, int], ...]
    replicas: int
    outputs: int
    budget: int


@dataclass(frozen=True)
class Upload:
    """A reference image to upload and wire into `node_id` before submission."""

    slot: str
    node_id: str
    name: str
    """The file name to upload as."""
    content: bytes
    """The approved bytes, read once when the grant was checked: upload these, not the file."""
    sha256: str


@dataclass(frozen=True)
class Materialized:
    """The reviewed graph with the approved seeds; each upload's node still holds its template
    image until `wired` names the stored file."""

    approval: Approval
    graph: ApiWorkflow
    difference: Difference
    uploads: tuple[Upload, ...]

    def wired(self, stored: Mapping[str, str]) -> ApiWorkflow:
        """The graph to submit, given the stored file name of each upload's node."""
        return wire_references(self.graph, stored)


def approve(
    candidate: Candidate,
    *,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
    scope: Collection[str],
    inputs: Mapping[str, str],
    seeds: Sequence[Mapping[str, int]],
    replicas: int,
    outputs: int,
    budget: int,
) -> Approval:
    """The grant for `candidate` on the terms given. A candidate that objects or is blocked, or
    terms the gate cannot honour, raise `Refusal`."""
    found = [*candidate.objections, *(_blocked(b) for b in candidate.blockers)]
    found.extend(_terms(seeds, replicas, outputs, budget))
    if found:
        raise Refusal(*found)
    return Approval(
        operation_id=operation_id,
        iteration_id=iteration_id,
        attempt_id=attempt_id,
        base=candidate.base,
        candidate=_digest(candidate.difference),
        scope=_names(scope),
        inputs=dict(inputs),
        seeds=_seeds(seeds),
        replicas=replicas,
        outputs=outputs,
        budget=budget,
    )


def materialize(
    target: Path,
    source: CatalogSource,
    approval: Approval | None,
    *,
    operation_id: str,
    iteration_id: str,
    attempt_id: str,
    scope: Collection[str],
    inputs: Mapping[str, str],
    seeds: Sequence[Mapping[str, int]],
    replicas: int,
    outputs: int,
    budget: int,
    edits: Sequence[SetControl] = (),
    platform_policy: Mapping[str, Any] | None = None,
) -> Materialized:
    """The exact graph `approval` covers, or `Refusal`.

    The request (identities, scope, inputs, seeds, counts, budget) must equal the grant. The
    change is then prepared again from `target`'s files and bytes as they are now, so a moved
    base, a changed or lost image, a lost resource, a different edit or any new objection refuses.
    The grant is never widened by what is found.
    """
    if approval is None:
        raise Refusal("No approval covers this submission.")
    asked = Approval(
        operation_id=operation_id,
        iteration_id=iteration_id,
        attempt_id=attempt_id,
        base=approval.base,
        candidate=approval.candidate,
        scope=_names(scope),
        inputs=dict(inputs),
        seeds=_seeds(seeds),
        replicas=replicas,
        outputs=outputs,
        budget=budget,
    )
    found = [
        f"The {field} presented differs from the approved {field}."
        for field in ("operation_id", "iteration_id", "attempt_id", *_TERMS)
        if getattr(asked, field) != getattr(approval, field)
    ]
    if found:
        raise Refusal(*found)
    prepared = prepare_materialization(
        target,
        source,
        scope=approval.scope,
        platform_policy=platform_policy,
        inputs=approval.inputs,
        base=approval.base,
        edits=edits,
    )
    candidate = prepared.candidate
    found = [*candidate.objections, *(_blocked(b) for b in candidate.blockers)]
    if not found and _digest(candidate.difference) != approval.candidate:
        found.append("The change is not the reviewed candidate: review it again.")
    if found:
        raise Refusal(*found)
    uploads = _uploads(prepared, approval.inputs)
    seeded = _seeded(prepared, approval)
    found = _outputs(prepared.graph, approval)
    if found:
        raise Refusal(*found)
    return Materialized(approval, seeded, candidate.difference, uploads)


_TERMS = ("scope", "inputs", "seeds", "replicas", "outputs", "budget")


def _terms(
    seeds: Sequence[Mapping[str, int]], replicas: int, outputs: int, budget: int
) -> list[str]:
    found: list[str] = []
    if replicas != REPLICAS:
        found.append(f"One grant covers {REPLICAS} replica; {replicas} were asked for.")
    if len(seeds) != replicas:
        found.append("The grant needs one set of seeds for each replica.")
    if any(
        isinstance(value, bool) or not isinstance(value, int)
        for replica in seeds
        for value in replica.values()
    ):
        found.append("A seed must be an integer.")
    if outputs < 1:
        found.append("The grant must expect at least one output.")
    if budget < replicas:
        found.append("The budget does not cover one submission for each replica.")
    return found


def _blocked(blocker: Blocker) -> str:
    where = f" of node {blocker.node_id}" if blocker.node_id else ""
    match blocker.kind:
        case "missing_image":
            return f"The reference image for slot {blocker.slot}{where} is missing or changed."
        case "missing_resource":
            return f"A resource the input {blocker.key}{where} names is not installed."
        case "discovery_failed":
            return "The installed nodes could not be read, so no resource was checked."


def _uploads(prepared: Prepared, approved: Mapping[str, str]) -> tuple[Upload, ...]:
    """The bound images as judged; refuses unless each one's bytes are the approved ones."""
    uploads: list[Upload] = []
    for reference in prepared.references:
        digest = hashlib.sha256(reference.content).hexdigest()
        if approved.get(reference.slot) != digest:
            raise Refusal(f"The reference image for slot {reference.slot} is not the approved one.")
        name = PurePosixPath(reference.image).name
        uploads.append(Upload(reference.slot, reference.node_id, name, reference.content, digest))
    if {u.slot for u in uploads} != approved.keys():
        raise Refusal("The bound reference images are not the approved inputs.")
    return tuple(uploads)


def _seeded(prepared: Prepared, approval: Approval) -> ApiWorkflow:
    """The judged graph with the approved seed of the one replica. The caller resolved every seed
    and none is drawn here, so a literal 0 is a seed like any other. Refuses unless the approved
    seeds are exactly the graph's seed inputs and leave every goal pin as pinned. The graph is
    copied, so the committed version's own seed values are never what is submitted or changed."""
    if prepared.catalog is None:
        raise Refusal(_blocked(Blocker(kind="discovery_failed")))
    wanted, _ = detect_seed_inputs(prepared.graph, prepared.catalog)
    (seeds,) = approval.seeds
    if set(seeds) != set(wanted):
        raise Refusal(
            f"The approved seeds name {sorted(seeds)}, but the graph's seed inputs are "
            f"{sorted(wanted)}."
        )
    pinned = {f"{pin.node_id}.{pin.key}": pin.value for pin in prepared.pins}
    held = [name for name, value in seeds.items() if name in pinned and pinned[name] != value]
    if held:
        raise Refusal(f"The goal pins {sorted(held)}, so the approved seed cannot replace it.")
    seeded: ApiWorkflow = copy.deepcopy(prepared.graph)
    for name, value in seeds.items():
        node_id, key = name.split(".", 1)
        seeded[node_id]["inputs"][key] = value
    return seeded


def _outputs(graph: ApiWorkflow, approval: Approval) -> list[str]:
    count = len(expected_outputs(graph))
    if count == approval.outputs:
        return []
    return [f"The graph saves {count} outputs, but the grant expects {approval.outputs}."]


def _names(scope: Collection[str]) -> tuple[str, ...]:
    return tuple(sorted(scope))


def _seeds(seeds: Sequence[Mapping[str, int]]) -> tuple[Mapping[str, int], ...]:
    return tuple(dict(replica) for replica in seeds)


def _digest(difference: Difference) -> str:
    text = json.dumps(difference.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()
