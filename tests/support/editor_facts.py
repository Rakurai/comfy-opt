"""The one place the editor-facts tests meet the interface the slice delivers.

`test_editor_facts.py` states what the editor must be told about a selected node. It does not
name the interface that tells it. The slice's first task binds `discover` to that interface and
maps its result onto the plain values below; nothing else in the tests changes. Until then
`discover` raises, so every test that needs the facts fails on the missing interface.

`discover` takes the committed target, the facade client (over a scripted session that replays
the recording through the real transport parser) and the selected node id. It takes no grant,
scope, policy or driver: the facts are those of the version.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from comfy_opt.comfy_client import ComfyClient

type Outcome = Literal["found", "none_known", "incomplete", "unavailable"]


@dataclass(frozen=True)
class Port:
    """A connection an installed type takes."""

    name: str
    type: str | None
    required: bool


@dataclass(frozen=True)
class Control:
    """A value an installed type takes, with the catalog's facts about it."""

    name: str
    type: str | None
    default: Any
    minimum: int | float | None
    maximum: int | float | None
    choices: tuple[str, ...] | None
    description: str | None


@dataclass(frozen=True)
class InstalledType:
    class_type: str
    description: str | None
    ports: tuple[Port, ...]
    controls: tuple[Control, ...]
    outputs: tuple[str, ...]


@dataclass(frozen=True)
class Inbound:
    input: str
    source_node: str
    source_slot: int
    type: str | None


@dataclass(frozen=True)
class Outbound:
    consumer_node: str
    input: str
    type: str | None


@dataclass(frozen=True)
class Subject:
    """The selected node as the version has it."""

    node_id: str
    class_type: str
    description: str | None
    inbound: tuple[Inbound, ...]
    outbound: tuple[Outbound, ...]
    controls: tuple[tuple[str, Any], ...]
    """The (name, current value) of each value input the node can change."""


@dataclass(frozen=True)
class MissingResource:
    node_id: str
    key: str
    alternatives: tuple[str, ...]


@dataclass(frozen=True)
class Facts:
    subject: Subject
    alternatives: tuple[InstalledType, ...]
    outcome: Outcome
    missing_resources: tuple[MissingResource, ...]
    original: object
    """The interface's own value, as delivered; the leakage check reads all of it."""


def discover(target: Path, client: ComfyClient, node_id: str) -> Facts:
    raise NotImplementedError("bind `discover` to the slice's discovery interface")
