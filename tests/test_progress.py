"""Draw detail must not become evidence or disclose other prompts."""

import asyncio
import io
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from loam.adapter import Assignment, ProgressStage
from PIL import Image

from comfy_opt.render import execute

from .shared import catalog, project, saved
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


@pytest.mark.parametrize("terminal", ["unavailable", "executed", "error", "fault"])
def test_assigned_nodes_before_prompt_reply_and_history_after_socket_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, terminal: str, caplog: pytest.LogCaptureFixture
) -> None:
    source = tmp_path / "graph.json"
    graph = {
        node: {"class_type": kind, "inputs": {}, "_meta": {"title": "private"}}
        for node, kind in [("1", "CheckpointLoaderSimple"), ("5", "KSampler"), ("6", "KSampler")]
    }
    graph["8"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": "foo"}}
    source.write_text(json.dumps(graph))
    job = Assignment(source, {}, {}, 1, 3, tmp_path / "submitted", tmp_path / "outputs", "scope")
    report = Readings()
    client_ids: list[str] = []
    prompts: list[str] = []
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
        if terminal == "fault":
            raise RuntimeError("private socket diagnostic")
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
        if req.url.path == "/object_info":
            return catalog(req)
        if req.url.path == "/prompt":
            prompts.append(json.loads(req.content)["client_id"])
            return httpx.Response(200, json={"prompt_id": "assigned"})
        if req.url.path == "/history/assigned":
            await asyncio.wait_for(report.observed.wait(), 2)
            outputs = {"8": {"images": [saved(tmp_path, "8", image.getvalue())]}}
            return httpx.Response(200, json={"assigned": {"outputs": outputs}})
        raise AssertionError(req.url)

    monkeypatch.setattr("comfy_opt.progress.connect", socket)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    ctx = project(tmp_path)
    asyncio.run(execute(ctx, job, report))
    assert prompts == client_ids and len(prompts) == 1
    assert report.completed == ["completed"]
    assert report.files[0].read_bytes() == image.getvalue()
    stages: list[str] = [stage for _, stage, *_ in report.events]
    assert stages.index("accepted") < stages.index("executing") < stages.index("cache")
    end = "unavailable" if terminal == "fault" else terminal
    assert stages.index(end) < stages.index("retrieving")
    if terminal == "fault":
        assert "socket" in caplog.text and "RuntimeError" in caplog.text
    assert "private" not in str(report.events) + caplog.text
    activity: list[tuple[int, str, str | None, int | None, int | None]] = []
    for draw, stage, label, value, maximum in report.events:
        if stage == end:
            activity.append((draw, stage, None, None, None))
        elif stage in ("node", "step"):
            assert label
            without_sizes = re.sub(r"\b\d+\s*[xX×]\s*\d+\b", "", label)
            (node,) = re.findall(r"\b\d+\b", without_sizes)
            assert ("CheckpointLoaderSimple" if node == "1" else "KSampler") in label
            activity.append((draw, stage, node, value, maximum))
    assert activity == [
        (3, "node", "1", None, None),
        (3, "node", "5", None, None),
        (3, "step", "5", 1, 10),
        (3, "node", "6", None, None),
        (3, "step", "6", 2, 10),
        (3, end, None, None, None),
    ]


def test_stalled_handshake_and_broken_callback_leave_the_draw_usable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    source = tmp_path / "workflow.json"
    source.write_text(
        json.dumps({"1": {"class_type": "SaveImage", "inputs": {"filename_prefix": "foo"}}})
    )
    job = Assignment(source, {}, {}, 1, 7, tmp_path / "submitted", tmp_path / "outputs", "scope")
    report = Results()  # Every progress callback raises.
    opening = asyncio.Event()
    image = io.BytesIO()
    Image.new("RGB", (2, 2)).save(image, format="PNG")

    @asynccontextmanager
    async def stalled(url: str, **kwargs: object) -> AsyncIterator[None]:
        opening.set()
        await asyncio.Event().wait()
        yield None

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return catalog(req)
        if req.url.path == "/prompt":
            assert opening.is_set()
            return httpx.Response(200, json={"prompt_id": "job"})
        if req.url.path == "/history/job":
            outputs = {"1": {"images": [saved(tmp_path, "1", image.getvalue())]}}
            return httpx.Response(200, json={"job": {"outputs": outputs}})
        raise AssertionError(req.url)

    monkeypatch.setattr("comfy_opt.progress.connect", stalled)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    ctx = project(tmp_path)
    asyncio.run(asyncio.wait_for(execute(ctx, job, report), 2))
    assert report.completed == ["completed"]
    assert report.files[0].read_bytes() == image.getvalue()
    assert "callback" in caplog.text and "RuntimeError" in caplog.text
