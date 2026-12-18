from __future__ import annotations

from collections.abc import Collection
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict


class InputSpec(BaseModel):
    """One declared input of a node type, in the order ComfyUI's UI lays its widgets out.

    `widget` inputs take a value from the UI's `widgets_values`; `link` inputs are
    connections. `control_after_generate` marks a widget that is followed by a UI-only
    control widget occupying one extra slot in `widgets_values`. Bounds keep the integer ComfyUI
    declared: a float field would round a seed maximum beyond 2**53. `required` is false for
    inputs ComfyUI lists as optional.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    kind: Literal["widget", "link"]
    control_after_generate: bool = False
    type: str | None = None
    default: Any = None
    minimum: int | float | None = None
    maximum: int | float | None = None
    choices: tuple[str, ...] | None = None
    description: str | None = None
    required: bool = True


class NodeSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    class_type: str
    inputs: tuple[InputSpec, ...]
    outputs: tuple[str, ...] = ()
    description: str | None = None


class NodeCatalog(BaseModel):
    """Node definitions keyed by class type. A type missing from `nodes` is not installed."""

    model_config = ConfigDict(frozen=True)

    nodes: dict[str, NodeSpec]


class CatalogSource(Protocol):
    """Whatever can read node definitions from a live ComfyUI. The facade implements it."""

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog: ...
