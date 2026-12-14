from __future__ import annotations

import asyncio
import contextlib
import json
import re
import threading
import time
from collections.abc import AsyncIterator, Callable, Collection, Mapping
from concurrent.futures import Future
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, Self

from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.types import CallToolResult, TextContent

from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels

PINNED_MCP_PACKAGE = "comfyui-mcp@0.52.208"
"""The server release the facade drives (ADR-0008)."""

_NODE_INFO_TOOL = "create_workflow"
_ENQUEUE_TOOL = "enqueue_workflow"
_QUEUE_TOOL = "queue"
_WORKFLOW_TOOL = "get_workflow"
_MODELS_TOOL = "list_local_models"
_STATS_TOOL = "get_system_stats"
_EMPTY_INSTALL = "No local models found."
_HEADING = re.compile(r"^## (?P<type>.+) \((?P<count>\d+)\)$")
_SCAN_DETAIL = re.compile(r" \(\d+(?:\.\d+)? MB\) — modified .*$")
_ABSENT_PREFIX = "No nodes found matching"
_WIDGET_TYPES = frozenset({"COMBO", "INT", "FLOAT", "STRING", "BOOLEAN"})
_SECTIONS = ("required", "optional")


class ComfyUnreachableError(ComfyOptError):
    """ComfyUI, or the MCP server in front of it, could not be reached."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__("comfy_unreachable", message, details)


@dataclass(frozen=True)
class ExecutionError:
    """The failed node of a run that ended in error, as the server's job status reports it."""

    node_id: str
    node_type: str
    message: str
    exception_type: str | None = None
    is_oom: bool = False


@dataclass(frozen=True)
class RunOutcome:
    """How a submitted run ended; `status` is the server's `status_str`, `"unknown"` if absent.

    `error` is set when the server reported the failed node.
    """

    prompt_id: str
    status: str
    error: ExecutionError | None = None


@dataclass(frozen=True)
class OutputRef:
    """One media file a run produced, as the history lists it."""

    node_id: str
    kind: str
    subfolder: str
    filename: str
    type: str


@dataclass(frozen=True)
class StrippedWorkflow:
    """The server's `strip` conversion: the API graph and its summary block."""

    graph: dict[str, Any]
    notes: str


class McpSession(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult: ...


type SessionFactory = Callable[[], AbstractAsyncContextManager[McpSession]]


def _stdio_session_factory(comfyui_url: str) -> SessionFactory:
    params = StdioServerParameters(
        command="npx",
        args=["-y", PINNED_MCP_PACKAGE],
        env={"COMFYUI_URL": comfyui_url},
    )

    @asynccontextmanager
    async def open_session() -> AsyncIterator[McpSession]:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            yield session

    return open_session


class ComfyClient:
    """Synchronous facade over the artokun MCP server. The only code that names its tools.

    One persistent session lives on a dedicated event-loop thread (ADR-0015), opened by the
    first read. Public methods block, including when called inside a running event loop.
    """

    def __init__(self, session_factory: SessionFactory) -> None:
        self._factory = session_factory
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._session: McpSession | None = None
        self._stop: asyncio.Event | None = None

    @classmethod
    def connect(cls, comfyui_url: str) -> ComfyClient:
        """A client backed by a real `comfyui-mcp` stdio session against `comfyui_url`."""
        return cls(_stdio_session_factory(comfyui_url))

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        with self._lock:
            loop, session = self._ensure_open()
            nodes: dict[str, NodeSpec] = {}
            for class_type in class_types:
                text = self._raw_node_info(loop, session, class_type)
                spec = _parse_exact_entry(text, class_type)
                if spec is not None:
                    nodes[class_type] = spec
        return NodeCatalog(nodes=nodes)

    def raw_node_info(self, node_type: str) -> str:
        """The server's verbatim text answer to a verbose `node_info` call for `node_type`."""
        with self._lock:
            loop, session = self._ensure_open()
            return self._raw_node_info(loop, session, node_type)

    def submit(self, graph: Mapping[str, Any]) -> str:
        """Enqueue an API graph; the `prompt_id` the server assigned."""
        arguments = {"action": "enqueue", "workflow": graph}
        payload = _json_object(self._locked_call(_ENQUEUE_TOOL, arguments), "enqueue_workflow")
        rejected = payload.get("rejected_outputs")
        if rejected:
            raise ComfyOptError(
                "comfy_rejected",
                f"ComfyUI rejected outputs of the submitted graph: {rejected}",
                {"rejected_outputs": rejected},
            )
        prompt_id = payload.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyOptError(
                "comfy_response_unrecognized",
                "enqueue_workflow answered without a prompt_id",
                {"tool": "enqueue_workflow"},
            )
        return prompt_id

    def await_completion(
        self, prompt_id: str, *, timeout_s: float = 600.0, poll_s: float = 1.0
    ) -> RunOutcome:
        """Block until the run is done. A failed run is an outcome; `done` alone completes."""
        deadline = time.monotonic() + timeout_s
        arguments = {"action": "status", "prompt_id": prompt_id}
        while True:
            payload = _json_object(self._locked_call(_QUEUE_TOOL, arguments), "queue")
            if payload.get("done") is True:
                status = payload.get("status_str")
                return RunOutcome(prompt_id, status if isinstance(status, str) else "unknown")
            if time.monotonic() >= deadline:
                raise ComfyOptError(
                    "run_timeout",
                    f"run {prompt_id!r} was not done within {timeout_s}s",
                    {"prompt_id": prompt_id, "timeout_s": timeout_s},
                )
            time.sleep(poll_s)

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]:
        """Every media file `prompt_id` produced, in the history's node and file order.

        A run the history does not know raises `comfy_response_unrecognized`; it is never an
        empty result.
        """
        raise NotImplementedError

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        """Save `ref`'s file into `dest_dir` and return its path; a file the server did not save
        there raises."""
        raise NotImplementedError

    def upload_reference(self, source: Path, name: str) -> str:
        """Upload `source` to ComfyUI's input directory as `name`; the name ComfyUI stored it
        under, which a loader node must be given."""
        raise NotImplementedError

    def logs(self, max_lines: int = 2000) -> str | None:
        """The last `max_lines` log lines, `""` when the server holds none, and `None` when the
        server cannot provide logs."""
        raise NotImplementedError

    def strip_workflow(self, ui_graph: Mapping[str, Any]) -> StrippedWorkflow:
        """The server's `strip` conversion of a UI graph to API format."""
        arguments = {"action": "strip", "graph": ui_graph, "format": "api"}
        blocks = self._locked_blocks(_WORKFLOW_TOOL, arguments)
        if len(blocks) < 2:
            raise _strip_unrecognized("the answer has no graph block")
        try:
            graph = json.loads(blocks[-1])
        except ValueError as exc:
            raise _strip_unrecognized("the last block is not JSON") from exc
        if not isinstance(graph, dict):
            raise _strip_unrecognized("the last block is not a JSON object")
        return StrippedWorkflow(graph=graph, notes=blocks[0])

    def installed_models(self) -> InstalledModels:
        """Every installed model file by type. A listing that is partial or undetermined raises."""
        text = self._locked_call(_MODELS_TOOL, {"action": "list"})
        return _parse_models(text)

    def check_reachable(self) -> None:
        """Return when ComfyUI answers a system-stats read; raise `ComfyUnreachableError` if not."""
        _json_object(self._locked_call(_STATS_TOOL, {"action": "stats"}), _STATS_TOOL)

    def close(self) -> None:
        with self._lock:
            loop, thread, stop = self._loop, self._thread, self._stop
            self._loop = self._thread = self._session = self._stop = None
            if loop is None or thread is None:
                return
            if stop is not None:
                loop.call_soon_threadsafe(stop.set)
            thread.join()
            loop.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _ensure_open(self) -> tuple[asyncio.AbstractEventLoop, McpSession]:
        if self._loop is not None and self._session is not None:
            return self._loop, self._session

        loop = asyncio.new_event_loop()
        opened: Future[tuple[McpSession, asyncio.Event]] = Future()
        thread = threading.Thread(
            target=self._serve, args=(loop, opened), name="comfy-opt-mcp", daemon=True
        )
        thread.start()
        try:
            session, stop = opened.result()
        except Exception as exc:
            thread.join()
            loop.close()
            raise ComfyUnreachableError(
                f"could not start the comfyui-mcp session: {exc}",
                {"reason": str(exc), "error_type": type(exc).__name__},
            ) from exc
        self._loop, self._thread, self._session, self._stop = loop, thread, session, stop
        return loop, session

    def _serve(
        self,
        loop: asyncio.AbstractEventLoop,
        opened: Future[tuple[McpSession, asyncio.Event]],
    ) -> None:
        async def run() -> None:
            stop = asyncio.Event()
            try:
                async with self._factory() as session:
                    opened.set_result((session, stop))
                    await stop.wait()
            except BaseException as exc:
                if not opened.done():
                    opened.set_exception(exc)
                    return
                raise

        asyncio.set_event_loop(loop)
        # Failures are already reported through `opened` or surface on the next call.
        with contextlib.suppress(BaseException):
            loop.run_until_complete(run())

    def _raw_node_info(
        self, loop: asyncio.AbstractEventLoop, session: McpSession, node_type: str
    ) -> str:
        arguments = {"action": "node_info", "node_type": node_type, "verbose": True}
        return self._call(loop, session, _NODE_INFO_TOOL, arguments)

    def _locked_blocks(self, tool: str, arguments: dict[str, Any]) -> list[str]:
        with self._lock:
            loop, session = self._ensure_open()
            return self._call_blocks(loop, session, tool, arguments)

    def _locked_call(self, tool: str, arguments: dict[str, Any]) -> str:
        return "".join(self._locked_blocks(tool, arguments))

    def _call(
        self,
        loop: asyncio.AbstractEventLoop,
        session: McpSession,
        tool: str,
        arguments: dict[str, Any],
    ) -> str:
        """Call one server tool; the joined text blocks of its result."""
        return "".join(self._call_blocks(loop, session, tool, arguments))

    def _call_blocks(
        self,
        loop: asyncio.AbstractEventLoop,
        session: McpSession,
        tool: str,
        arguments: dict[str, Any],
    ) -> list[str]:
        """Call one server tool; the text blocks of its result."""
        future = asyncio.run_coroutine_threadsafe(session.call_tool(tool, arguments), loop)
        try:
            result = future.result()
        except ComfyOptError:
            raise
        except Exception as exc:
            raise ComfyUnreachableError(
                f"{tool} call failed: {exc}",
                {"reason": str(exc), "error_type": type(exc).__name__},
            ) from exc
        blocks = [c.text for c in result.content if isinstance(c, TextContent)]
        if result.isError:
            text = "".join(blocks)
            raise ComfyUnreachableError(f"{tool} reported an error: {text}", {"reason": text})
        return blocks


def _json_object(text: str, tool: str) -> dict[str, Any]:
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise ComfyOptError(
            "comfy_response_unrecognized", f"{tool} answered with text that is not JSON",
            {"tool": tool},
        ) from exc
    if not isinstance(payload, dict):
        raise ComfyOptError(
            "comfy_response_unrecognized", f"{tool} answered with JSON that is not an object",
            {"tool": tool},
        )
    return payload


def _models_unrecognized(why: str) -> ComfyOptError:
    return ComfyOptError(
        "comfy_response_unrecognized",
        f"list_local_models answer is not a complete listing: {why}",
        {"tool": _MODELS_TOOL, "reason": why},
    )


def _parse_models(text: str) -> InstalledModels:
    """The one place that interprets the `list` answer; anything unverifiable raises."""
    if text.strip() == _EMPTY_INSTALL:
        return InstalledModels(by_type={})
    by_type: dict[str, list[str]] = {}
    counts: dict[str, int] = {}
    current: list[str] | None = None
    for line in text.splitlines():
        if not line.strip() or line[0].isspace():
            continue
        heading = _HEADING.match(line)
        if heading is not None:
            model_type = heading["type"]
            if model_type in by_type:
                raise _models_unrecognized(f"type {model_type!r} is listed twice")
            current = by_type[model_type] = []
            counts[model_type] = int(heading["count"])
        elif line.startswith("- ") and current is not None:
            current.append(_SCAN_DETAIL.sub("", line[2:]))
        else:
            raise _models_unrecognized(f"unexpected line {line[:80]!r}")
    if not by_type:
        raise _models_unrecognized("no model types and not the empty-install answer")
    for model_type, files in by_type.items():
        if len(files) != counts[model_type]:
            raise _models_unrecognized(
                f"{model_type!r} declares {counts[model_type]} files but lists {len(files)}"
            )
    return InstalledModels(by_type={t: tuple(f) for t, f in by_type.items()})


def _strip_unrecognized(why: str) -> ComfyOptError:
    return ComfyOptError(
        "comfy_response_unrecognized",
        f"get_workflow strip answer is not a summary and a graph: {why}",
        {"tool": "get_workflow", "reason": why},
    )


def _unrecognized(node_type: str, why: str) -> ComfyOptError:
    return ComfyOptError(
        "catalog_unrecognized",
        f"node_info output for {node_type!r} is not a node definition: {why}",
        {"node_type": node_type, "reason": why},
    )


def _check_listing(nodes: Any, node_type: str) -> None:
    """An over-cap listing never resolves a type; fail when it lists the exact name."""
    if not isinstance(nodes, list) or not all(isinstance(n, dict) for n in nodes):
        raise _unrecognized(node_type, "malformed over-cap listing")
    if any(n.get("name") == node_type for n in nodes):
        raise ComfyOptError(
            "catalog_unresolved",
            f"node type {node_type!r} is listed but the server's match cap hides its definition",
            {"node_type": node_type},
        )


def _parse_exact_entry(text: str, node_type: str) -> NodeSpec | None:
    """The one place that interprets `node_info` output; `None` means the type is absent."""
    if text.startswith(_ABSENT_PREFIX):
        return None
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise _unrecognized(node_type, "not JSON") from exc
    if not isinstance(payload, dict):
        raise _unrecognized(node_type, "not a JSON object")
    if "count" in payload and "nodes" in payload:
        _check_listing(payload["nodes"], node_type)
        return None
    entry = payload.get(node_type)
    if entry is None:
        return None
    if not isinstance(entry, dict) or not isinstance(entry.get("input"), dict):
        raise _unrecognized(node_type, "entry has no input definitions")

    inputs: list[InputSpec] = []
    declared: dict[str, Any] = entry["input"]
    orders = entry.get("input_order")
    for section in _SECTIONS:
        definitions = declared.get(section) or {}
        if not isinstance(definitions, dict):
            raise _unrecognized(node_type, f"input.{section} is not an object")
        names = list(definitions)
        if isinstance(orders, dict) and orders.get(section) is not None:
            ordered = orders[section]
            if not isinstance(ordered, list):
                raise _unrecognized(node_type, f"input_order.{section} is not a list")
            names = [*ordered, *(n for n in names if n not in ordered)]
        for name in names:
            if name not in definitions:
                raise _unrecognized(node_type, f"input_order names unknown input {name!r}")
            inputs.append(_input_spec(node_type, name, definitions[name]))
    return NodeSpec(class_type=node_type, inputs=tuple(inputs))


def _input_spec(node_type: str, name: str, definition: Any) -> InputSpec:
    if not isinstance(definition, list) or not definition:
        raise _unrecognized(node_type, f"input {name!r} has no type")
    kind_type = definition[0]
    options = definition[1] if len(definition) > 1 else {}
    if not isinstance(options, dict):
        raise _unrecognized(node_type, f"input {name!r} options are not an object")
    is_widget = (isinstance(kind_type, list) or kind_type in _WIDGET_TYPES) and not options.get(
        "forceInput", False
    )
    if not is_widget:
        return InputSpec(name=name, kind="link")
    return InputSpec(
        name=name,
        kind="widget",
        control_after_generate=bool(options.get("control_after_generate", False)),
    )
