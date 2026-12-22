"""Domain configuration for the plugin: the settings Optimus passes to every hook."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from comfy_opt.core.policy import FreezeEntry

MIN_SAMPLE_COUNT = 1
MAX_SAMPLE_COUNT = 8


class PluginSettings(BaseModel):
    """Unknown keys are refused at every level, naming the field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    frozen: tuple[FreezeEntry, ...] = ()
    sample_count: int = Field(default=1, ge=MIN_SAMPLE_COUNT, le=MAX_SAMPLE_COUNT)
