"""Draw detail must not become evidence or disclose other prompts."""

import asyncio
import io
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from loam.adapter import Assignment, Context, ProgressStage
from PIL import Image

from comfy_opt.render import execute

from .test_cache import Results


class Readings(Results):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[tuple[int, ProgressStage, str | None, int | None, int | None]] = []
        self.observed = asyncio.Event()

    async def progress(
        self,
        draw: int,
        stage: ProgressStage,
        label: str | None = None,
        value: int | None = None,
        maximum: int | None = None,
    ) -> None:
        self.events.append((draw, stage, label, value, maximum))
        if stage in ("unavailable", "executed", "error"):
            self.observed.set()


@pytest.mark.parametrize("terminal", ["unavailable", "executed", "error"])
def test_assigned_nodes_before_prompt_reply_and_history_after_socket_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminal: str
) -> None:
    source = tmp_path / "graph.json"
    graph = {
        node: {"class_type": kind, "inputs": {}, "_meta": {"title": "private"}}
        for node, kind in [("1", "CheckpointLoaderSimple"), ("5", "KSampler"), ("6", "KSampler")]
    }
    source.write_text(json.dumps(graph))
    job = Assignment(source, {}, {}, 1, 3, tmp_path / "submitted", tmp_path / "outputs", "scope")
    report = Readings()
    client_ids: list[str] = []
    image = io.BytesIO()
    Image.new("RGB", (2, 2)).save(image, format="PNG")

    def event(kind: str, **values: object) -> str:
        return json.dumps({"type": kind, "data": {"prompt_id": "assigned", **values}})

    async def frames() -> AsyncIterator[str | bytes]:
        yield b"binary preview"
        yield event("executing", node="1", prompt_id="manual")
        yield event("execution_error", client_id="other", exception_message="private")
        yield event("execution_start")
        yield event("execution_cached", nodes=["private"])
        yield event("executing", node="1")
        yield event("executing", node="5")
        yield event("progress", node="5", value=1, max=10)
        yield event("progress", node="5", value=1, max=10)
        yield event("executing", node="6")
        yield event("progress", node="5", value=9, max=10)
        yield event("progress", node="6", value=2, max=10)
        if terminal == "unavailable":
            raise OSError("socket disconnected")
        if terminal == "executed":
            yield event("execution_success")
        else:
            yield event("execution_error", exception_message="private", traceback=["private"])

    @asynccontextmanager
    async def socket(url: str, **kwargs: object) -> AsyncIterator[AsyncIterator[str | bytes]]:
        client_ids.append(httpx.URL(url).params["clientId"])
        yield frames()

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/prompt":
            assert client_ids == [json.loads(req.content)["client_id"]]
            return httpx.Response(200, json={"prompt_id": "assigned"})
        if req.url.path == "/history/assigned":
            await asyncio.wait_for(report.observed.wait(), 2)
            outputs = {"8": {"images": [{"filename": "result.png"}]}}
            return httpx.Response(200, json={"assigned": {"outputs": outputs}})
        assert req.url.path == "/view"
        return httpx.Response(200, content=image.getvalue())

    monkeypatch.setattr("comfy_opt.progress.connect", socket)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    ctx = Context({}, [], [], {}, None, asyncio.Event())
    asyncio.run(execute(ctx, job, report))
    assert report.completed == ["completed"]
    assert len(report.submissions) == 1
    assert report.files[0].read_bytes() == image.getvalue()
    assert [stage for _, stage, *_ in report.events] == [
        "submitting",
        "accepted",
        "executing",
        "cache",
        "node",
        "node",
        "step",
        "node",
        "step",
        terminal,
        "retrieving",
    ]
    assert "private" not in str(report.events)
    assert report.events[4:9] == [
        (3, "node", "CheckpointLoaderSimple · node 1", None, None),
        (3, "node", "KSampler · node 5", None, None),
        (3, "step", "KSampler · node 5", 1, 10),
        (3, "node", "KSampler · node 6", None, None),
        (3, "step", "KSampler · node 6", 2, 10),
    ]
