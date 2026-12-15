"""The schemas optimus validates `manifest.platform_config` and `policy.platform_policy` with.

Unknown keys are rejected at every level so a misspelled block is not silently ignored. The
freeze rules live in `core.policy`, shared with `parse_policy`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt

from comfy_opt.core.policy import TuningPolicy

DEFAULT_RUN_TIMEOUT_S = 900.0


class RoleEndpoint(BaseModel):
    """One model endpoint. The key is read from the named environment variable, never stored."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)


class RoleEndpoints(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    frontier: RoleEndpoint
    local: RoleEndpoint


class PlatformConfig(BaseModel):
    """`output_root` is resolved against the target when relative and defaults to `output/`;
    `run_timeout_s` bounds the wait for one run, in seconds.
    `role_endpoints` is optional here and required only by `clo optimize` at chain start."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    comfyui_url: str | None = None
    output_root: str | None = None
    run_timeout_s: StrictInt | StrictFloat = Field(default=DEFAULT_RUN_TIMEOUT_S, gt=0)
    role_endpoints: RoleEndpoints | None = None


class PlatformPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tuning: TuningPolicy = Field(default_factory=TuningPolicy)
