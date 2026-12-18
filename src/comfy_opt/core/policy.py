"""The parts of `clo/policy.yaml` comfy-opt reads: the primary metric and the tuning freezes."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    ValidationError,
    field_validator,
)

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.yaml_mapping import read_mapping

POLICY_FILE = "clo/policy.yaml"
WEIGHTED_BLEND = "weighted_blend"


class FreezeEntry(BaseModel):
    """One frozen input; the single definition of a well-formed freeze."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: Annotated[str, StringConstraints(min_length=1)]
    key: Annotated[str, StringConstraints(min_length=1)]

    @field_validator("node_id", mode="before")
    @classmethod
    def _integer_node_id(cls, value: Any) -> Any:
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return value


class TuningPolicy(BaseModel):
    """The `tuning` block of `platform_policy`; absent `frozen` means nothing is frozen."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    frozen: tuple[FreezeEntry, ...] = ()

    @field_validator("frozen")
    @classmethod
    def _no_repeats(cls, entries: tuple[FreezeEntry, ...]) -> tuple[FreezeEntry, ...]:
        for index, entry in enumerate(entries):
            if entry in entries[:index]:
                raise ValueError(f"frozen entry #{index} repeats an earlier entry")
        return entries


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)

    primary_metric: str
    freezes: tuple[FreezeEntry, ...]


def _invalid(message: str) -> ComfyOptError:
    return ComfyOptError("invalid_policy", f"{POLICY_FILE}: {message}", {"file": POLICY_FILE})


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    location = first["loc"]
    if len(location) > 1 and isinstance(location[1], int):
        return f"frozen entry #{location[1]}: {first['msg']}"
    return first["msg"].removeprefix("Value error, ")


def _freezes(document: Mapping[str, Any]) -> tuple[FreezeEntry, ...]:
    platform = document.get("platform_policy")
    tuning = platform.get("tuning") if isinstance(platform, Mapping) else None
    frozen = tuning.get("frozen") if isinstance(tuning, Mapping) else None
    if frozen is None:
        return ()
    if not isinstance(frozen, list):
        raise _invalid("tuning.frozen must be a list")
    try:
        return TuningPolicy.model_validate({"frozen": frozen}).frozen
    except ValidationError as error:
        raise _invalid(_first_problem(error)) from error


def parse_policy(document: Mapping[str, Any]) -> Policy:
    """Validate a parsed `policy.yaml`; a malformed freeze entry raises `invalid_policy`."""
    objective = document.get("objective")
    metric = objective.get("primary_metric") if isinstance(objective, Mapping) else None
    if not isinstance(metric, str):
        raise _invalid("objective.primary_metric must be a string")
    return Policy(primary_metric=metric, freezes=_freezes(document))


def load_freezes(directory: Path) -> tuple[FreezeEntry, ...]:
    """The freezes in `clo/policy.yaml` whatever its objective says; no file freezes nothing."""
    if not (directory / POLICY_FILE).exists():
        return ()
    return _freezes(read_mapping(directory / POLICY_FILE, "invalid_policy", POLICY_FILE))


def load_policy(directory: Path) -> Policy:
    """Read and validate `clo/policy.yaml` under `directory`."""
    return parse_policy(read_mapping(directory / POLICY_FILE, "invalid_policy", POLICY_FILE))
