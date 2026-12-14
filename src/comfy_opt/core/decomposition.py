"""Mechanical decomposition of an API-format template into grouped surface values."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

type Surfaces = dict[str, dict[str, dict[str, Any]]]
"""Surface file name (`sampler.yaml`) to node ID to input name to value."""


def decompose(template: Mapping[str, Any]) -> Surfaces:
    """Group every non-connection input of `template` into surface files.

    A node with no value inputs has no entry, and a file with no entries is absent.
    """
    raise NotImplementedError
