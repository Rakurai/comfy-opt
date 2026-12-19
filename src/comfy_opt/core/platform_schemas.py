"""The schemas optimus validates `manifest.platform_config` and `policy.platform_policy` with.

Unknown keys are rejected at every level so a misspelled block is not silently ignored. The
freeze rules live in `core.policy`, shared with `parse_policy`.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.policy import POLICY_FILE, TuningPolicy
from comfy_opt.core.yaml_mapping import read_mapping

DEFAULT_RUN_TIMEOUT_S = 900.0
DEFAULT_SEED_REPLICAS = 4
DEFAULT_BIMODALITY_THRESHOLD = 0.3
DEFAULT_ANALYST_TIMEOUT_S = 120


ANALYST_KEY_ENV = "COMFY_OPT_ANALYST_API_KEY"
"""The variable holding the analyst's key; the manifest declares it optional for the evaluator."""


class AnalystEndpoint(BaseModel):
    """The visual analyst's endpoint. The key is read from `ANALYST_KEY_ENV`; it is never stored."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1)


class PlatformConfig(BaseModel):
    """`output_root` is resolved against the target when relative and defaults to `clo/output`;
    `run_timeout_s` bounds the wait for one run, in seconds.
    `bimodality_threshold` is the instability flag cutoff in (0, 1].
    `analyst_timeout_s` bounds one visual-analyst request, in seconds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_root: str | None = None
    run_timeout_s: StrictInt | StrictFloat = Field(default=DEFAULT_RUN_TIMEOUT_S, gt=0)
    bimodality_threshold: StrictInt | StrictFloat = Field(
        default=DEFAULT_BIMODALITY_THRESHOLD, gt=0, le=1
    )
    analyst_timeout_s: StrictInt | StrictFloat = Field(default=DEFAULT_ANALYST_TIMEOUT_S, gt=0)


class PlatformPolicy(BaseModel):
    """`seed_replicas` is the number of replicas per evaluation; `analyst` is the optional visual
    analyst's endpoint, without which images are retained unjudged."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tuning: TuningPolicy = Field(default_factory=TuningPolicy)
    analyst: AnalystEndpoint | None = None
    seed_replicas: StrictInt = Field(default=DEFAULT_SEED_REPLICAS, ge=1)


def load_platform_policy(path: Path) -> PlatformPolicy:
    """The `platform_policy` block of the policy file at `path`, the one optimus passes as
    `config.policy_path`; defaults when the file or the block is absent."""
    if not path.is_file():
        return PlatformPolicy()
    block = read_mapping(path, "invalid_policy", POLICY_FILE).get("platform_policy") or {}
    try:
        return PlatformPolicy.model_validate(block)
    except ValidationError:
        raise ComfyOptError(
            "invalid_policy", f"{POLICY_FILE}: platform_policy is invalid", {"file": POLICY_FILE}
        ) from None
