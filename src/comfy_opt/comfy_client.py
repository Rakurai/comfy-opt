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
from comfy_opt.core.platform_schemas import DEFAULT_RUN_TIMEOUT_S

PINNED_MCP_PACKAGE = "comfyui-mcp@0.52.208"
"""The server release the facade drives (ADR-0008)."""

_WITHHELD_MARKER = "is withheld by COMFYUI_MCP_TOOL_ACTION_ALLOW"
_NODE_INFO_TOOL = "create_workflow"
_ENQUEUE_TOOL = "enqueue_workflow"
_QUEUE_TOOL = "queue"
_MODELS_TOOL = "list_local_models"
_STATS_TOOL = "get_system_stats"
_HISTORY_TOOL = "get_history"
_IMAGE_TOOL = "get_image"
_UPLOAD_TOOL = "upload_image"
_REJECTED_CODE = "WORKFLOW_EXECUTION_ERROR"
_PREVIEW_DIMENSION = 16
_MEDIA_KEYS = frozenset({"images", "videos", "video", "gifs"})
_EXECUTION_HEADING = "## Execution: "
_OUTPUTS_HEADING = re.compile(r"^### Outputs\b")
_NODE_LINE = re.compile(r"^- Node (?P<id>[^:\s]+):(?P<rest>.*)$")
_KEY_LINE = re.compile(r"^  - (?P<key>[^:→\s]+) → \*\*(?P<files>.*)\*\*\s*$")
_INLINE_KEY = re.compile(r"^\s*(?P<key>[^:→\s]+) → \*\*(?P<files>.*)\*\*\s*$")
_FILE_ENTRY = re.compile(r"(?P<file>.+?) \(type=(?P<type>[^)]*)\)(?:, |$)")
_UPLOAD_NAME = re.compile(r"^Filename: (?P<name>.+)$", re.MULTILINE)
_NO_LOG_LINES = "No log lines found"
_LOGS_UNAVAILABLE = "Failed to fetch ComfyUI logs"
_EMPTY_INSTALL = "No local models found."
_HEADING = re.compile(r"^## (?P<type>.+) \((?P<count>\d+)\)$")
_SCAN_DETAIL = re.compile(r" \(\d+(?:\.\d+)? MB\) — modified .*$")
_ABSENT_PREFIX = "No nodes found matching"
_WIDGET_TYPES = frozenset({"COMBO", "INT", "FLOAT", "STRING", "BOOLEAN"})
_SECTIONS = ("required", "optional")


@dataclass(frozen=True)
class Operation:
    """One public facade method and the server tool and action it calls."""

    method: str
    tool: str
    action: str


OPERATIONS: tuple[Operation, ...] = (
    Operation("node_catalog", _NODE_INFO_TOOL, "node_info"),
    Operation("node_matches", _NODE_INFO_TOOL, "node_info"),
    Operation("raw_node_info", _NODE_INFO_TOOL, "node_info"),
    Operation("submit", _ENQUEUE_TOOL, "enqueue"),
    Operation("await_completion", _QUEUE_TOOL, "status"),
    Operation("run_outputs", _HISTORY_TOOL, "list"),
    Operation("fetch_output", _IMAGE_TOOL, "get"),
    Operation("upload_reference", _UPLOAD_TOOL, "image"),
    Operation("logs", _STATS_TOOL, "logs"),
    Operation("installed_models", _MODELS_TOOL, "list"),
    Operation("check_reachable", _STATS_TOOL, "stats"),
)
"""Every facade method with the server tool and action it calls; the server is launched allowing
exactly those tools and actions."""


def _allowed_tools() -> str:
    return ",".join(dict.fromkeys(op.tool for op in OPERATIONS))


def _allowed_actions() -> str:
    return ",".join(dict.fromkeys(f"{op.tool}:{op.action}" for op in OPERATIONS))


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


class McpSession(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult: ...


type SessionFactory = Callable[[], AbstractAsyncContextManager[McpSession]]


def _stdio_session_factory(comfyui_url: str) -> SessionFactory:
    params = StdioServerParameters(
        command="npx",
        args=["-y", PINNED_MCP_PACKAGE],
        env={
            "COMFYUI_URL": comfyui_url,
            "COMFYUI_MCP_TOOL_ALLOW": _allowed_tools(),
            "COMFYUI_MCP_TOOL_ACTION_ALLOW": _allowed_actions(),
        },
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

    def node_matches(self, query: str) -> NodeCatalog:
        """Every definition the server's substring match for `query` returns, parsed as exact
        reads are. A listing without definitions raises `catalog_unresolved`."""
        with self._lock:
            loop, session = self._ensure_open()
            text = self._raw_node_info(loop, session, query)
        return NodeCatalog(nodes=_parse_matches(text, query))

    def raw_node_info(self, node_type: str) -> str:
        """The server's verbatim text answer to a verbose `node_info` call for `node_type`."""
        with self._lock:
            loop, session = self._ensure_open()
            return self._raw_node_info(loop, session, node_type)

    def submit(self, graph: Mapping[str, Any]) -> str:
        """Enqueue an API graph; the `prompt_id` the server assigned."""
        arguments = {"action": "enqueue", "workflow": graph}
        blocks, is_error = self._locked_result(_ENQUEUE_TOOL, arguments)
        text = "".join(blocks)
        if is_error:
            raise _enqueue_failure(text)
        payload = _json_object(text, "enqueue_workflow")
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
        self, prompt_id: str, *, timeout_s: float = DEFAULT_RUN_TIMEOUT_S, poll_s: float = 1.0
    ) -> RunOutcome:
        """Block until the run is done. A failed run is an outcome; `done` alone completes."""
        deadline = time.monotonic() + timeout_s
        arguments = {"action": "status", "prompt_id": prompt_id}
        while True:
            payload = _json_object(self._locked_call(_QUEUE_TOOL, arguments), "queue")
            if payload.get("done") is True:
                status = payload.get("status_str")
                return RunOutcome(
                    prompt_id,
                    status if isinstance(status, str) else "unknown",
                    _execution_error(payload.get("error")),
                )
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
        text = self._locked_call(_HISTORY_TOOL, {"action": "list", "prompt_id": prompt_id})
        return _parse_history(text, prompt_id)

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        """Save `ref`'s file into `dest_dir` and return its path; a file the server did not save
        there raises."""
        save_dir = dest_dir.absolute()
        arguments = {
            "action": "get",
            "filename": ref.filename,
            "subfolder": ref.subfolder,
            "type": ref.type,
            "save_dir": str(save_dir),
            "max_preview_dimension": _PREVIEW_DIMENSION,
        }
        text = self._locked_call(_IMAGE_TOOL, arguments)
        saved = save_dir / ref.filename
        if not saved.is_file():
            raise ComfyOptError(
                "comfy_response_unrecognized",
                f"get_image did not save {ref.filename!r} into {save_dir}: {text[:200]!r}",
                {"tool": _IMAGE_TOOL, "filename": ref.filename},
            )
        return saved

    def upload_reference(self, source: Path, name: str) -> str:
        """Upload `source` to ComfyUI's input directory as `name`; the name ComfyUI stored it
        under, which a loader node must be given."""
        arguments = {"action": "image", "source_path": str(source), "filename": name}
        text = self._locked_call(_UPLOAD_TOOL, arguments)
        found = _UPLOAD_NAME.search(text)
        if found is None:
            raise ComfyOptError(
                "comfy_response_unrecognized",
                "upload_image answered without a Filename line",
                {"tool": _UPLOAD_TOOL},
            )
        return found["name"].strip()

    def logs(self, max_lines: int = 2000) -> str | None:
        """The last `max_lines` log lines, `""` when the server holds none, and `None` when the
        server cannot provide logs."""
        arguments = {"action": "logs", "max_lines": max_lines}
        blocks, is_error = self._locked_result(_STATS_TOOL, arguments)
        text = "".join(blocks)
        if is_error:
            if _LOGS_UNAVAILABLE in text:
                return None
            raise ComfyUnreachableError(
                f"{_STATS_TOOL} reported an error: {text}", {"reason": text}
            )
        return "" if text.startswith(_NO_LOG_LINES) else text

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

    def _locked_result(self, tool: str, arguments: dict[str, Any]) -> tuple[list[str], bool]:
        with self._lock:
            loop, session = self._ensure_open()
            return self._call_result(loop, session, tool, arguments)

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
        """Call one server tool; the text blocks of its result. A tool error is unreachable."""
        blocks, is_error = self._call_result(loop, session, tool, arguments)
        if is_error:
            text = "".join(blocks)
            raise ComfyUnreachableError(f"{tool} reported an error: {text}", {"reason": text})
        return blocks

    def _call_result(
        self,
        loop: asyncio.AbstractEventLoop,
        session: McpSession,
        tool: str,
        arguments: dict[str, Any],
    ) -> tuple[list[str], bool]:
        """Call one server tool; its text blocks and whether the server flagged an error."""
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
        if result.isError and _WITHHELD_MARKER in "".join(blocks):
            text = "".join(blocks)
            raise ComfyOptError(
                "comfy_action_withheld",
                f"{tool} was attempted outside the actions the facade is launched with: {text}",
                {"tool": tool, "arguments": sorted(arguments), "reason": text},
            )
        return blocks, bool(result.isError)


def _enqueue_failure(text: str) -> ComfyOptError:
    """The error for an `enqueue` tool error: a rejection by its envelope code, else a fault."""
    try:
        envelope = json.loads(text)
    except ValueError:
        envelope = None
    if isinstance(envelope, dict) and envelope.get("error") == _REJECTED_CODE:
        details = envelope.get("details")
        details = details if isinstance(details, dict) else {}
        return ComfyOptError(
            "comfy_rejected",
            str(envelope.get("message", "ComfyUI rejected the submitted graph")),
            {"status": details.get("status"), "node_errors": details.get("node_errors")},
        )
    return ComfyUnreachableError(f"{_ENQUEUE_TOOL} reported an error: {text}", {"reason": text})


def _execution_error(error: Any) -> ExecutionError | None:
    """The failed node from a status `error` object; `current_inputs` and the traceback are
    deliberately not read."""
    if not isinstance(error, dict):
        return None
    node_id, node_type = error.get("node_id"), error.get("node_type")
    if node_id is None or not isinstance(node_type, str):
        return None
    exception_type = error.get("exception_type")
    return ExecutionError(
        node_id=str(node_id),
        node_type=node_type,
        message=str(error.get("exception_message", "")),
        exception_type=exception_type if isinstance(exception_type, str) else None,
    )


def _history_unrecognized(prompt_id: str, why: str) -> ComfyOptError:
    return ComfyOptError(
        "comfy_response_unrecognized",
        f"get_history answer for {prompt_id!r} is not an execution record: {why}",
        {"tool": _HISTORY_TOOL, "prompt_id": prompt_id, "reason": why},
    )


def _file_refs(node_id: str, key: str, files: str) -> list[OutputRef]:
    refs: list[OutputRef] = []
    position = 0
    while position < len(files):
        entry = _FILE_ENTRY.match(files, position)
        if entry is None:
            raise ValueError(f"unreadable file list {files[:80]!r}")
        subfolder, _, filename = entry["file"].rpartition("/")
        refs.append(OutputRef(node_id, key, subfolder, filename, entry["type"]))
        position = entry.end()
    return refs


def _parse_history(text: str, prompt_id: str) -> tuple[OutputRef, ...]:
    """The one place that interprets the `get_history` `list` markdown."""
    lines = text.splitlines()
    if not lines or lines[0] != f"{_EXECUTION_HEADING}{prompt_id}":
        raise _history_unrecognized(prompt_id, f"unexpected answer {text[:80]!r}")
    refs: list[OutputRef] = []
    in_outputs = False
    node_id: str | None = None
    try:
        for line in lines[1:]:
            if line.startswith("#"):
                in_outputs = _OUTPUTS_HEADING.match(line) is not None
                node_id = None
                continue
            if not in_outputs:
                continue
            node = _NODE_LINE.match(line)
            if node is not None:
                node_id = node["id"]
                inline = _INLINE_KEY.match(node["rest"])
                if inline is not None and inline["key"] in _MEDIA_KEYS:
                    refs.extend(_file_refs(node_id, inline["key"], inline["files"]))
                continue
            key_line = _KEY_LINE.match(line)
            if key_line is not None and node_id is not None and key_line["key"] in _MEDIA_KEYS:
                refs.extend(_file_refs(node_id, key_line["key"], key_line["files"]))
    except ValueError as exc:
        raise _history_unrecognized(prompt_id, str(exc)) from exc
    return tuple(refs)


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


def _node_payload(text: str, node_type: str) -> dict[str, Any] | None:
    """The JSON object a `node_info` answer carries; `None` when the server found no match."""
    if text.startswith(_ABSENT_PREFIX):
        return None
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise _unrecognized(node_type, "not JSON") from exc
    if not isinstance(payload, dict):
        raise _unrecognized(node_type, "not a JSON object")
    return payload


def _parse_exact_entry(text: str, node_type: str) -> NodeSpec | None:
    """The exact type's definition from a `node_info` answer; `None` means the type is absent."""
    payload = _node_payload(text, node_type)
    if payload is None:
        return None
    if "count" in payload and "nodes" in payload:
        _check_listing(payload["nodes"], node_type)
        return None
    entry = payload.get(node_type)
    if entry is None:
        return None
    return _node_spec(entry, node_type)


def _parse_matches(text: str, query: str) -> dict[str, NodeSpec]:
    """Every definition a `node_info` answer carries. A name listing defines nothing, so it is an
    incomplete answer rather than an empty one."""
    payload = _node_payload(text, query)
    if payload is None:
        return {}
    if "count" in payload and "nodes" in payload:
        _check_listing(payload["nodes"], query)
        raise ComfyOptError(
            "catalog_unresolved",
            f"the server's match cap listed names for {query!r} without their definitions",
            {"node_type": query},
        )
    return {name: _node_spec(entry, name) for name, entry in payload.items()}


def _node_spec(entry: Any, node_type: str) -> NodeSpec:
    """The one place that interprets a node definition."""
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
            inputs.append(
                _input_spec(node_type, name, definitions[name]).model_copy(
                    update={"required": section == "required"}
                )
            )
    return NodeSpec(
        class_type=node_type,
        inputs=tuple(inputs),
        outputs=_output_types(entry.get("output")),
        description=_text(entry.get("description")),
    )


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _output_types(declared: Any) -> tuple[str, ...]:
    """Output port types in slot order; a sparse or malformed `output` declares none."""
    if isinstance(declared, list) and all(isinstance(t, str) for t in declared):
        return tuple(declared)
    return ()


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _choices(kind_type: Any, options: dict[str, Any]) -> tuple[str, ...] | None:
    declared = kind_type if isinstance(kind_type, list) else options.get("options")
    if isinstance(declared, list) and all(isinstance(c, str) for c in declared):
        return tuple(declared)
    return None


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
    port_type = "COMBO" if isinstance(kind_type, list) else kind_type
    if not isinstance(port_type, str):
        port_type = None
    description = _text(options.get("tooltip"))
    if not is_widget:
        return InputSpec(name=name, kind="link", type=port_type, description=description)
    return InputSpec(
        name=name,
        kind="widget",
        control_after_generate=bool(options.get("control_after_generate", False)),
        type=port_type,
        default=options.get("default"),
        minimum=_number(options.get("min")),
        maximum=_number(options.get("max")),
        choices=_choices(kind_type, options),
        description=description,
    )
