"""The parts of `clo/policy.yaml` comfy-opt reads: the primary metric and the tuning freezes."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

POLICY_FILE = "clo/policy.yaml"
WEIGHTED_BLEND = "weighted_blend"


class FreezeEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    node_id: str
    key: str


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)

    primary_metric: str
    freezes: tuple[FreezeEntry, ...]


def parse_policy(document: Mapping[str, Any]) -> Policy:
    """Validate a parsed `policy.yaml`; a malformed freeze entry raises `invalid_policy`."""
    raise NotImplementedError


def load_policy(directory: Path) -> Policy:
    """Read and validate `clo/policy.yaml` under `directory`."""
    raise NotImplementedError
