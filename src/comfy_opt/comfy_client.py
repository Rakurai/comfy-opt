from __future__ import annotations

from collections.abc import Callable, Collection
from contextlib import AbstractAsyncContextManager
from types import TracebackType
from typing import Any, Protocol, Self

from mcp.types import CallToolResult

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError


class ComfyUnreachableError(ComfyOptError):
    """ComfyUI, or the MCP server in front of it, could not be reached."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__("comfy_unreachable", message, details)


class McpSession(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult: ...


type SessionFactory = Callable[[], AbstractAsyncContextManager[McpSession]]


class ComfyClient:
    """Synchronous facade over the artokun MCP server. The only code that names its tools."""

    def __init__(self, session_factory: SessionFactory) -> None:
        raise NotImplementedError

    @classmethod
    def connect(cls, comfyui_url: str) -> ComfyClient:
        """A client backed by a real `comfyui-mcp` stdio session against `comfyui_url`."""
        raise NotImplementedError

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
