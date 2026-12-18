"""The recorded ComfyUI 0.47.0 catalog, read through the real facade.

`fixtures/node_info_pinned.json` holds answers to selected `node_info` queries. The server's
verbose `VAEDecode` answer also defines `VAEDecodeTiled`, so a query for a type is answered from
whichever recorded answer defines it, and from the server's "No nodes found" text otherwise.
"""

from __future__ import annotations

import json
from typing import Any

from comfy_opt.core.catalog import NodeCatalog
from tests.support.fakes import FakeCatalogSource
from tests.support.mcp_fakes import NODE_INFO, Reply, ScriptedSession, client_over, reply
from tests.support.ui import load_fixture

CLASS_TYPES = (
    "CheckpointLoaderSimple",
    "CLIPTextEncode",
    "EmptyLatentImage",
    "KSampler",
    "SaveImage",
    "VAEDecode",
    "VAEDecodeTiled",
)
SEED_MAXIMUM = 18446744073709552000
"""The `KSampler` seed maximum as the recording writes it; `float` rounds it to 2**64."""
CHECKPOINT_CHOICES = (
    "Illustrious-XL-v2.0.safetensors",
    "ltx-2-19b-dev-fp8.safetensors",
    "ltx-2.3-22b-distilled-1.1.safetensors",
)


def _answer(arguments: dict[str, Any]) -> Reply:
    wanted = arguments["node_type"]
    for call in load_fixture("node_info_pinned.json")["calls"]:
        if call["text"].startswith("{") and wanted in json.loads(call["text"]):
            return reply(call["text"])
    return reply(f'No nodes found matching "{wanted}"')


def recorded_session(**overrides: Reply) -> ScriptedSession:
    """A session that answers `node_info` from the recording; `overrides` maps a queried type to
    the reply it gets instead (a tool error, or another recorded text)."""

    def answer(arguments: dict[str, Any]) -> Reply:
        return overrides.get(arguments["node_type"]) or _answer(arguments)

    return ScriptedSession({NODE_INFO: answer})


def recorded_catalog(class_types: tuple[str, ...] = CLASS_TYPES) -> NodeCatalog:
    with client_over(recorded_session()) as client:
        return client.node_catalog(class_types)


def recorded_listing() -> str:
    """The recorded over-cap answer: a name listing with no definitions."""
    (listing,) = (
        str(call["text"])
        for call in load_fixture("node_info_pinned.json")["calls"]
        if call["arguments"]["node_type"] == "Image"
    )
    return listing


def recorded_source() -> FakeCatalogSource:
    return FakeCatalogSource(recorded_catalog())
