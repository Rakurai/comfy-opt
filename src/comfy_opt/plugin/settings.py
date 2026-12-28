"""Domain configuration for the plugin: the settings Optimus passes to every hook."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.policy import FreezeEntry


class PluginSettings(BaseModel):
    """Unknown keys are refused at every level, naming the field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    frozen: tuple[FreezeEntry, ...] = ()
