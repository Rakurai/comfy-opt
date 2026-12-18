"""Inspect an accepted workflow version and prepare a proposed change to it, before any render.

Interface only: the behavior is specified by `tests/test_inspect_version.py`,
`tests/test_prepare_change.py` and `tests/test_catalog_facts.py`.

A version is a target's committed files; a proposal is its uncommitted edit, as the Check hook
receives it. Both a person and a scripted search call `prepare_change` with the platform policy
that grants them freezes and scope (`tuning.frozen`, `tuning.scope.nodes`), so they see the same
difference and objections. `catalog` facts reach `InputSpec` and `NodeSpec` through the facade's
single `node_info` parser. Unavailable resources and missing images are blockers: they leave the
candidate inspectable and never alter it.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.catalog import CatalogSource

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
    minimum: float | None
    maximum: float | None
    choices: tuple[str, ...] | None
    seed: bool
    frozen: bool
    pinned: bool


class InspectedNode(_Value):
    node_id: str
    class_type: str
    controls: tuple[Control, ...]
    links: tuple[Link, ...]

    def control(self, name: str) -> Control:
        raise NotImplementedError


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
    """Bound slot name to the sha256 of its image: the input identities a review saw."""

    def node(self, node_id: str) -> InspectedNode:
        raise NotImplementedError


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


def inspect_version(target: Path, source: CatalogSource) -> Inspection:
    raise NotImplementedError


def prepare_change(
    target: Path,
    source: CatalogSource,
    *,
    platform_policy: Mapping[str, Any] | None = None,
    inputs: Mapping[str, str] | None = None,
) -> Candidate:
    raise NotImplementedError
