"""What a platform tells the engine about one workflow change before anything is submitted.

`write_request` applies a literal request as an offline file edit in a checkout. `plan_candidate`
judges a checkout, whoever edited it, with the one preparation (`change`) and reports its
effects, inputs, settings, seed policy and expected work. Both are free of the engine's types: the
adapter, the only module that imports them, converts.

A literal request is `{"edits": [{"node_id": ..., "key": ..., "value": ...}, ...]}`, the same
exact change `SetControl` states. The engine compares the plan with its own grant, so no grant is
read here and nothing here widens one.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, JsonValue, StrictStr, ValidationError

from comfy_opt import control_files
from comfy_opt.change import (
    Blocker,
    Difference,
    Reference,
    SetControl,
    prepare_materialization,
    prepare_working_files,
)
from comfy_opt.core.assembler import expected_outputs, graph_sha256
from comfy_opt.core.bindings import image_exists
from comfy_opt.core.catalog import CatalogSource, NodeCatalog
from comfy_opt.core.decomposition import is_connection
from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.locations import control_location, node_location
from comfy_opt.core.references import ReferencePlan
from comfy_opt.core.seeds import replica_count, resolve_seed_inputs
from comfy_opt.core.template import read_template
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.runner import Staged

type Code = Literal[
    "invalid_request",
    "edit_refused",
    "objection",
    "missing_resource",
    "missing_image",
    "image_changed",
    "discovery_failed",
    "no_output",
]
"""Why a request or a candidate cannot be executed: one value per kind of problem."""

type SeedPolicy = dict[str, int | Literal["draw"]]


@dataclass(frozen=True)
class Problem:
    code: Code
    message: str


@dataclass(frozen=True)
class Plan:
    """What executing the checkout would do. `targets` name the effects of the change against its
    base (none without one), `inputs` map each bound slot to the project path of its image, and
    `facts` identify the judged graph for the execution that follows."""

    problems: tuple[Problem, ...]
    inputs: dict[str, str]
    targets: tuple[str, ...]
    settings: dict[str, Any]
    seed: SeedPolicy
    submissions: int
    replicas: int
    outputs: int
    facts: dict[str, Any]
    staged: Staged
    """What this judgement read, for the execution that follows: it submits these and reads
    the files, images and node catalog of the checkout no more."""


class _Edit(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    node_id: StrictStr
    key: StrictStr
    value: JsonValue


class _Request(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    edits: list[_Edit]


_SHAPE = 'a request is {"edits": [{"node_id": "...", "key": "...", "value": ...}]}'


def write_request(request: Mapping[str, object], candidate_dir: Path) -> tuple[Problem, ...]:
    """Write the literal `request` into the surface files of `candidate_dir`, or say why not.

    Nothing is read from or sent to ComfyUI. A request the platform cannot read, or an edit that
    a pin, a freeze, a binding or the files' own shape refuses, writes nothing and is a problem
    that names the node and input.
    """
    try:
        parsed = _Request.model_validate(request)
    except ValidationError as error:
        places = ", ".join(
            ".".join(str(part) for part in e["loc"]) or "(request)" for e in error.errors()
        )
        message = f"The request is not a literal edit ({places}); {_SHAPE}."
        return (Problem("invalid_request", message),)
    if not parsed.edits:
        return (Problem("invalid_request", f"The request names no edit; {_SHAPE}."),)
    edits = tuple(SetControl(node_id=e.node_id, key=e.key, value=e.value) for e in parsed.edits)
    return tuple(
        Problem("edit_refused", message)
        for message in control_files.write_change(candidate_dir, edits=edits)
    )


def plan_candidate(
    candidate_dir: Path,
    source: CatalogSource,
    *,
    project: Path,
    base: str | None,
    platform_policy: Mapping[str, Any] | None,
    configured_replicas: int,
) -> Plan:
    """Judge the files of `candidate_dir` once, against one snapshot of `source`'s node catalog.

    With a `base` the files are the candidate's proposal against that version, read through Git;
    without one they are judged as they stand and name no effect. `project` is the original
    project, where a bound image the version never held in Git lives. `configured_replicas` is
    the number of replicas a drawn seed needs.
    """
    if base is None:
        working = prepare_working_files(candidate_dir, source)
        graph, catalog, pins, references = (
            working.graph, working.catalog, working.pins, working.references
        )  # fmt: skip
        objections, blockers, difference = working.objections, working.blockers, None
        project = candidate_dir
    else:
        prepared = prepare_materialization(
            candidate_dir,
            source,
            scope=None,
            platform_policy=platform_policy,
            base=base,
            project=project,
        )
        graph, catalog, pins, references = (
            prepared.graph, prepared.catalog, prepared.pins, prepared.references
        )  # fmt: skip
        candidate = prepared.candidate
        objections, blockers, difference = (
            candidate.objections, candidate.blockers, candidate.difference
        )  # fmt: skip
    problems = [Problem("objection", message) for message in objections]
    problems.extend(
        _problem(blocker)
        for blocker in blockers
        # Working files name no change to review. An unreadable catalog then only costs the seed
        # detection its catalog (it falls back to names and records so), as a run always did.
        if not (base is None and blocker.kind == "discovery_failed")
    )
    problems.extend(_changed_images(references, project))
    inputs = {reference.slot: reference.source for reference in references}
    template = read_template(candidate_dir) if graph else {}
    seed, replicas = _seed_policy(graph, catalog, pins, template, configured_replicas)
    saves = len(expected_outputs(graph))
    if graph and not saves:
        problems.append(Problem("no_output", "The workflow saves no image."))
    staged = Staged(
        graph=graph,
        template=template,
        catalog=catalog,
        pins=pins,
        references=tuple(
            ReferencePlan(
                slot=r.slot,
                node_id=r.node_id,
                image=r.image,
                path=candidate_dir / r.image,
                content=r.content,
                sha256=hashlib.sha256(r.content).hexdigest(),
            )
            for r in references
        ),
    )
    return Plan(
        problems=tuple(problems),
        inputs=inputs,
        targets=_targets(difference),
        settings=_settings(graph, seed, references),
        seed=seed,
        submissions=replicas if graph else 0,
        replicas=replicas if graph else 0,
        outputs=replicas * saves,
        facts={"graph_sha256": graph_sha256(graph)},
        staged=staged,
    )


def _problem(blocker: Blocker) -> Problem:
    where = f" of node {blocker.node_id}" if blocker.node_id else ""
    match blocker.kind:
        case "missing_image":
            message = f"The reference image for slot {blocker.slot}{where} is missing."
            return Problem("missing_image", message)
        case "missing_resource":
            message = f"The input {blocker.key}{where} names a resource ComfyUI does not have."
            return Problem("missing_resource", message)
        case "discovery_failed":
            message = "The installed nodes could not be read, so no resource was checked."
            return Problem("discovery_failed", message)


def _changed_images(references: tuple[Reference, ...], project: Path) -> list[Problem]:
    """A reference whose bytes are not those the project holds at the path the engine will hash.

    The engine identifies an input by the project's file at the reported path, so an image that
    differs there is another image than the one the selected version reviewed. A file the project
    lacks is the engine's own finding."""
    found: list[Problem] = []
    for reference in references:
        if not image_exists(project, reference.source):
            continue
        try:
            current = (project / reference.source).read_bytes()
        except OSError:
            continue
        if hashlib.sha256(current).digest() != hashlib.sha256(reference.content).digest():
            found.append(
                Problem(
                    "image_changed",
                    f"The reference image for slot {reference.slot} in the project is not the "
                    "image of the selected version.",
                )
            )
    return found


def _targets(difference: Difference | None) -> tuple[str, ...]:
    if difference is None:
        return ()
    found = {node_location(change.node_id) for change in difference.nodes}
    found |= {control_location(change.node_id, change.key) for change in difference.controls}
    found |= {control_location(change.node_id, change.key) for change in difference.links}
    return tuple(sorted(found))


def _seed_policy(
    graph: ApiWorkflow,
    catalog: NodeCatalog | None,
    pins: tuple[PinnedInput, ...],
    template: ApiWorkflow,
    configured: int,
) -> tuple[SeedPolicy, int]:
    if not graph:
        return {}, 0
    resolved, _ = resolve_seed_inputs(graph, template, catalog, pins)
    policy: SeedPolicy = {
        control_location(i.node_id, i.key): "draw" if i.resolution == "random" else i.value
        for i in resolved
    }
    return policy, replica_count(resolved, configured)


def _settings(
    graph: ApiWorkflow, seed: SeedPolicy, references: tuple[Reference, ...]
) -> dict[str, Any]:
    """Every value input the submitted graph holds, except what the seed policy and the reference
    uploads decide: a seed is drawn or fixed per replica, and a loader's image is the upload."""
    uploaded = {reference.node_id for reference in references}
    return {
        control_location(node_id, key): value
        for node_id, node in graph.items()
        for key, value in node["inputs"].items()
        if not is_connection(value)
        and control_location(node_id, key) not in seed
        and not (node_id in uploaded and key == "image")
    }
