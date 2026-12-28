"""A frozen workflow input, as the plugin settings name it."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    field_validator,
)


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
