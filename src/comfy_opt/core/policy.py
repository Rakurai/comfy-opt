"""The parts of `clo/policy.yaml` comfy-opt reads: the primary metric and the tuning freezes."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.yaml_mapping import read_mapping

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


def _invalid(message: str) -> ComfyOptError:
    return ComfyOptError("invalid_policy", f"{POLICY_FILE}: {message}", {"file": POLICY_FILE})


def _freeze_entry(index: int, entry: Any) -> FreezeEntry:
    where = f"frozen entry #{index}"
    if not isinstance(entry, Mapping):
        raise _invalid(f"{where} must be a mapping of node_id and key")
    if set(entry) != {"node_id", "key"}:
        raise _invalid(f"{where} must have exactly the fields node_id and key")
    node_id = entry["node_id"]
    if isinstance(node_id, int) and not isinstance(node_id, bool):
        node_id = str(node_id)
    if not isinstance(node_id, str) or not node_id:
        raise _invalid(f"{where}: node_id must be a non-empty string")
    key = entry["key"]
    if not isinstance(key, str) or not key:
        raise _invalid(f"{where}: key must be a non-empty string")
    return FreezeEntry(node_id=node_id, key=key)


def _freezes(document: Mapping[str, Any]) -> tuple[FreezeEntry, ...]:
    platform = document.get("platform_policy")
    tuning = platform.get("tuning") if isinstance(platform, Mapping) else None
    frozen = tuning.get("frozen") if isinstance(tuning, Mapping) else None
    if frozen is None:
        return ()
    if not isinstance(frozen, list):
        raise _invalid("tuning.frozen must be a list")
    entries: list[FreezeEntry] = []
    for index, raw in enumerate(frozen):
        entry = _freeze_entry(index, raw)
        if entry in entries:
            raise _invalid(f"frozen entry #{index} repeats an earlier entry")
        entries.append(entry)
    return tuple(entries)


def parse_policy(document: Mapping[str, Any]) -> Policy:
    """Validate a parsed `policy.yaml`; a malformed freeze entry raises `invalid_policy`."""
    objective = document.get("objective")
    metric = objective.get("primary_metric") if isinstance(objective, Mapping) else None
    if not isinstance(metric, str):
        raise _invalid("objective.primary_metric must be a string")
    return Policy(primary_metric=metric, freezes=_freezes(document))


def load_policy(directory: Path) -> Policy:
    """Read and validate `clo/policy.yaml` under `directory`."""
    return parse_policy(read_mapping(directory / POLICY_FILE, "invalid_policy", POLICY_FILE))
