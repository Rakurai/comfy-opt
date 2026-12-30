"""Optional, prompt-scoped detail. Only HTTP establishes the draw outcome."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx
from loam.adapter import ExecuteReport, Object, ProgressStage
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

log = logging.getLogger(__name__)


@dataclass
class DrawProgress:
    report: ExecuteReport
    draw: int
    graph: Object
    client_id: str
    warned: bool = False
    assigned: asyncio.Event = field(default_factory=asyncio.Event)
    prompt_id: str | None = None
    started: bool = False
    ended: bool = False
    dynamic: dict[str, int] = field(default_factory=dict)
    node: str | None = None
    label: str | None = None
    last: tuple[ProgressStage, str | None, int | None, int | None] | None = None

    def warn(self, operation: str, exc: Exception) -> None:
        if not self.warned:
            self.warned = True
            log.warning(
                "Draw %d progress %s failed (%s)", self.draw, operation, type(exc).__name__
            )

    async def send(
        self,
        stage: ProgressStage,
        label: str | None = None,
        value: int | None = None,
        maximum: int | None = None,
    ) -> None:
        reading = (stage, label, value, maximum)
        if self.last == reading:
            return
        self.last = reading
        try:
            # Loam publishes in-process. Drop a stalled or failed progress callback.
            async with asyncio.timeout(0):
                await self.report.progress(self.draw, stage, label, value, maximum)
        except Exception as exc:
            self.warn("callback", exc)

    async def accept(self, pid: str) -> None:
        self.prompt_id = pid
        await self.send("accepted")
        self.assigned.set()
        # Consume already-buffered starts before a fast /history response.
        await asyncio.sleep(0)

    async def queue(self, state: str | None) -> None:
        # A delayed queue read must not overwrite newer detail from the socket.
        if self.started or self.ended:
            return
        if state == "pending":
            await self.send("queued")
        elif state == "running":
            self.started = True
            await self.send("executing")
        elif self.last and self.last[0] == "queued":
            # Queue accounting cleared the wait. A new pending result must
            # restore it even if no socket detail arrived in the meantime.
            self.last = None

    async def listen(self, base: httpx.URL) -> None:
        try:
            url = base.join("ws").copy_with(
                scheme="wss" if base.scheme == "https" else "ws",
                params={"clientId": self.client_id},
            )
            async with connect(
                str(url), proxy=None, open_timeout=0.25, close_timeout=0, max_queue=32
            ) as socket:
                # The socket's bounded receive queue keeps early messages until
                # POST /prompt tells us which ones belong to this draw.
                await self.assigned.wait()
                async for frame in socket:
                    if isinstance(frame, str):
                        await self.message(frame)
                    if self.ended:
                        return
        except (OSError, WebSocketException):
            # Connection failure is expected on targets without live detail.
            pass
        except Exception as exc:
            self.warn("socket processing", exc)
        if not self.ended:
            await self.assigned.wait()
            await self.send("unavailable")

    async def message(self, frame: str) -> None:
        try:
            message = json.loads(frame)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        data = message.get("data")
        if not isinstance(data, dict) or data.get("prompt_id") != self.prompt_id:
            return
        if data.get("client_id", self.client_id) != self.client_id:
            return
        kind = message.get("type")
        if kind == "execution_start":
            await self.queue("running")
        elif kind == "execution_cached":
            nodes = data.get("nodes")
            if isinstance(nodes, list) and nodes:
                self.started = True
                await self.send("cache", f"{len(nodes)} node(s)")
        elif kind == "executing" and isinstance(data.get("node"), (str, int)):
            self.started = True
            self.node = str(data["node"])
            self.label = self.node_label(self.node)
            await self.send("node", self.label)
        elif kind == "progress" and self.node is not None and str(data.get("node")) == self.node:
            value, maximum = data.get("value"), data.get("max")
            if (
                type(value) is int
                and type(maximum) is int
                and maximum > 0
                and 0 <= value <= maximum
            ):
                await self.send("step", self.label, value, maximum)
        elif kind in ("execution_success", "execution_error", "execution_interrupted"):
            self.ended = True
            await self.send("executed" if kind == "execution_success" else "error")

    def node_label(self, node: str) -> str:
        # Never display titles, arguments, dynamic paths or raw target messages.
        kind = self.graph.get(node, {}).get("class_type")
        if not isinstance(kind, str) or not re.fullmatch(r"[\w.-]{1,80}", kind):
            kind = "ComfyUI"
        if re.fullmatch(r"[0-9:]{1,40}", node):
            return f"{kind} · node {node}"
        if node in self.graph:
            return f"{kind} · graph position {list(self.graph).index(node) + 1}"
        number = self.dynamic.setdefault(node, len(self.dynamic) + 1)
        return f"{kind} · dynamic node {number}"


@asynccontextmanager
async def watch(
    report: ExecuteReport, draw: int, graph: Object, client_id: str, base: httpx.URL
) -> AsyncIterator[DrawProgress]:
    progress = DrawProgress(report, draw, graph, client_id)
    task = asyncio.create_task(progress.listen(base))
    try:
        yield progress
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
