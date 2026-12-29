"""Project configuration and sampling controls for ComfyUI workflows."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from comfy_opt.core.policy import FreezeEntry


class Configuration(BaseModel):
    """Project configuration. Unknown keys are refused, naming the field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    frozen: tuple[FreezeEntry, ...] = Field(
        default=(),
        description=(
            "Workflow inputs the operator freezes. They stay fixed across edits and execution, "
            "and take precedence over every other control."
        ),
    )


class ExecutionControls(BaseModel):
    """Per-iteration controls for what stays fixed and what may vary across samples."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    fixed: tuple[FreezeEntry, ...] = Field(
        default=(),
        description=(
            "Workflow inputs that must keep their value across the samples of this iteration. "
            "A fixed input beats a vary entry for the same input."
        ),
    )
    vary: tuple[FreezeEntry, ...] = Field(
        default=(),
        description=(
            "Workflow inputs the executor may vary across samples. Empty leaves randomness to "
            "the executor's discretion; nonempty authorizes variation only in the named inputs."
        ),
    )


class PluginSettings(Configuration, ExecutionControls):
    """Optimus merges configuration and controls into one flat dict, so hooks accept all three."""

    model_config = ConfigDict(frozen=True, extra="forbid")
