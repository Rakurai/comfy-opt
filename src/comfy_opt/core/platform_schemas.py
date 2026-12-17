"""The schemas optimus validates `manifest.platform_config` and `policy.platform_policy` with.

Unknown keys are rejected at every level so a misspelled block is not silently ignored. The
freeze rules live in `core.policy`, shared with `parse_policy`.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, field_validator

from comfy_opt.core.policy import TuningPolicy

DEFAULT_RUN_TIMEOUT_S = 900.0
DEFAULT_SEED_REPLICAS = 4
DEFAULT_BIMODALITY_THRESHOLD = 0.3
DEFAULT_ANALYST_TIMEOUT_S = 120


class RoleEndpoint(BaseModel):
    """One model endpoint. The key is read from the named environment variable, never stored."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)

    @field_validator("base_url")
    @classmethod
    def _no_credentials_in_url(cls, value: str) -> str:
        """The URL reaches the trust audit, so it must not carry userinfo."""
        parts = urlsplit(value)
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise ValueError("base_url must not contain credentials; use api_key_env")
        return value


class RoleEndpoints(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier: RoleEndpoint
    local: RoleEndpoint


class PlatformConfig(BaseModel):
    """`output_root` is resolved against the target when relative and defaults to `output/`;
    `run_timeout_s` bounds the wait for one run, in seconds.
    `seed_replicas` is the number of replicas per evaluation, `chain_seed` overrides the derived
    chain seed, and `bimodality_threshold` is the instability flag cutoff in (0, 1].
    `analyst_timeout_s` bounds one visual-analyst request, in seconds.
    `role_endpoints` is optional here and required only by `clo optimize` at chain start."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    comfyui_url: str | None = None
    output_root: str | None = None
    run_timeout_s: StrictInt | StrictFloat = Field(default=DEFAULT_RUN_TIMEOUT_S, gt=0)
    role_endpoints: RoleEndpoints | None = None
    seed_replicas: StrictInt = Field(default=DEFAULT_SEED_REPLICAS, ge=1)
    chain_seed: StrictInt | None = None
    bimodality_threshold: StrictInt | StrictFloat = Field(
        default=DEFAULT_BIMODALITY_THRESHOLD, gt=0, le=1
    )
    analyst_timeout_s: StrictInt | StrictFloat = Field(default=DEFAULT_ANALYST_TIMEOUT_S, gt=0)


class PlatformPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tuning: TuningPolicy = Field(default_factory=TuningPolicy)
