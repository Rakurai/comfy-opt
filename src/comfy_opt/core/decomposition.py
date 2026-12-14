"""Mechanical decomposition of an API-format template into grouped surface values."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

type Surfaces = dict[str, dict[str, dict[str, Any]]]
"""Surface file name (`sampler.yaml`) to node ID to input name to value."""

# Tested in order; the first substring match wins.
_FILE_BY_CLASS_FRAGMENT = (
    ("TextEncode", "prompts.yaml"),
    ("Sampler", "sampler.yaml"),
    ("Loader", "model.yaml"),
)
_FALLBACK_FILE = "misc.yaml"


def _is_connection(value: Any) -> bool:
    """A connection is `[node_id, slot_index]`: a string then an integer that is not a bool."""
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], str)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def _file_for(class_type: str) -> str:
    for fragment, file in _FILE_BY_CLASS_FRAGMENT:
        if fragment in class_type:
            return file
    return _FALLBACK_FILE


def decompose(template: Mapping[str, Any]) -> Surfaces:
    """Group every non-connection input of `template` into surface files.

    A node with no value inputs has no entry, and a file with no entries is absent.
    """
    surfaces: Surfaces = {}
    for node_id, node in template.items():
        values = {
            name: deepcopy(value)
            for name, value in node.get("inputs", {}).items()
            if not _is_connection(value)
        }
        if values:
            surfaces.setdefault(_file_for(node["class_type"]), {})[node_id] = values
    return surfaces
