"""The schemas optimus validates `manifest.platform_config` and `policy.platform_policy` with.

Unknown keys are rejected at every level so a misspelled block is not silently ignored. The
freeze rules live in `core.policy`, shared with `parse_policy`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from comfy_opt.core.policy import TuningPolicy


class PlatformConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    comfyui_url: str | None = None


class PlatformPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tuning: TuningPolicy = Field(default_factory=TuningPolicy)
