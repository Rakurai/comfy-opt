"""ComfyUI history distinguishes new output from cached branches."""

import asyncio
import io
import json
from pathlib import Path

import httpx
import pytest
from loam.adapter import Assignment, Object, ProgressStage
from loam.models import Diagnostic
from PIL import Image

from comfy_opt.render import execute

from .shared import catalog, project, saved


class Results:
    def __init__(self) -> None:
        self.prompts: list[Object] = []
        self.limitation: str | None = None
        self.late_files: list[Path] = []
        self.facts: list[Object] = []
        self.submissions: list[Object] = []
        self.files: list[Path] = []
        self.completed: list[str] = []
        self.diagnostics: list[Diagnostic] = []

    async def progress(
        self,
        draw: int,
        stage: ProgressStage,
        label: str | None = None,
        value: int | None = None,
        maximum: int | None = None,
    ) -> None:
        raise RuntimeError("Progress unavailable")

    async def submitted(self, draw: int, evidence: Object) -> None:
        self.submissions.append(evidence)

    async def late(self, draw: int, path: Path) -> None:
        self.late_files.append(path)

    async def output(self, draw: int, path: Path, media_type: str) -> None:
        self.files.append(path)

    async def finished(
        self, draw: int, outcome: str, facts: Object, diagnostics: list[Diagnostic]
    ) -> None:
        self.facts.append(facts)
        self.completed.append(outcome)
        self.diagnostics.extend(diagnostics)


def test_siblings_get_independent_files_and_cached_branches_add_no_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "workflow.json"
    graph: Object = {
        "1": {"class_type": "KSampler", "inputs": {"seed": 9007199254740993}},
        **{
            k: {
                "class_type": "SaveImage",
                "inputs": {"filename_prefix": "preview", "images": ["1", 0]},
            }
            for k in ("2", "3")
        },
    }
    source.write_text(json.dumps(graph))
    requests: list[Object] = []
    image = io.BytesIO()
    Image.new("RGB", (2, 2)).save(image, format="PNG")
    cache: set[str] = set()

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return catalog(req)
        if req.url.path == "/prompt":
            requests.append(json.loads(req.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "job"})
        if req.url.path == "/history/job":
            cached = []
            for k in ("2", "3"):
                prefix = requests[-1][k]["inputs"]["filename_prefix"]
                if prefix in cache and not (k == "3" and len(requests) == 4):
                    cached.append(k)
                cache.add(prefix)
            return httpx.Response(
                200,
                json={
                    "job": {
                        "status": {
                            "completed": True,
                            "messages": [["execution_cached", {"nodes": cached}]],
                        },
                        "outputs": {
                            k: {
                                "images": [
                                    saved(
                                        tmp_path,
                                        k,
                                        image.getvalue(),
                                        scope,
                                        2 if k == "3" and len(requests) == 4 else 1,
                                    )
                                ]
                            }
                            for k in ("2", "3")
                        },
                    }
                },
            )
        raise AssertionError(req.url)

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("No WebSocket")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    for i, scope in enumerate(("one", "two", "one", "one")):
        dest = tmp_path / str(i)
        policy = {"path": "/1/inputs/seed", "policy": "fixed", "start": 9007199254740993}
        job = Assignment(
            source, {"randomness": [policy]}, {}, 1, 1, dest / "submitted", dest / "outputs", scope
        )
        ctx = project(tmp_path)
        results = Results()
        done = asyncio.run(execute(ctx, job, results))
        (evidence,) = results.submissions
        assert json.loads((job.submitted_dir / evidence["file"]).read_text()) == requests[-1]
        assert requests[-1]["1"]["inputs"]["seed"] == 9007199254740993
        fresh = {"2_00001_.png", "3_00001_.png"} if i < 2 else set()
        if i == 3:
            fresh.add("3_00002_.png")
        assert {p.name for p in results.files} == fresh
        assert results.completed == ([] if i == 2 else ["completed"])
        if i >= 2:
            assert "cached" in str(done.limitation)


def _jpeg_cut_short() -> bytes:
    """A JPEG whose header is intact but whose pixel data ends early."""
    noise = Image.frombytes("RGB", (64, 64), bytes(range(256)) * 48)
    buffer = io.BytesIO()
    noise.save(buffer, format="JPEG")
    return buffer.getvalue()[:-400]


def _draw_with(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    files: dict[str, bytes],
    job: Assignment | None = None,
) -> Results:
    tmp_path.mkdir(exist_ok=True)
    if job is None:
        source = tmp_path / "workflow.json"
        save = {"class_type": "SaveImage", "inputs": {"filename_prefix": "p", "images": ["1", 0]}}
        source.write_text(json.dumps({str(i): save for i in range(2, 2 + len(files))}))
        job = Assignment(source, {}, {}, 1, 1, tmp_path / "s", tmp_path / "o", "scope")
    outputs = {
        str(i): {"images": [saved(tmp_path, str(i), files[name], job.output_scope)]}
        for i, name in enumerate(files, start=2)
    }

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return catalog(req)
        if req.url.path == "/prompt":
            results.prompts.append(json.loads(req.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "job"})
        if req.url.path == "/history/job":
            done = {"status": {"completed": True}, "outputs": outputs}
            return httpx.Response(200, json={"job": done})
        raise AssertionError(req.url)

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("No WebSocket")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    results = Results()
    results.limitation = asyncio.run(execute(project(tmp_path), job, results)).limitation
    return results


def test_submitted_links_distinguish_direct_copy_from_disconnected_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = tmp_path / "output" / "old.png"
    image.parent.mkdir()
    Image.new("RGB", (2, 2)).save(image)
    source = tmp_path / "workflow.json"
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "input.png"}},
        "2": {"class_type": "SaveImage", "inputs": {"filename_prefix": "p", "images": ["5", 0]}},
        "3": {"class_type": "SaveImage", "inputs": {"filename_prefix": "p", "images": ["4", 0]}},
        "4": {"class_type": "EmptyImage", "inputs": {}},
        "5": {"class_type": "ImageScaleBy", "inputs": {"image": ["1", 0], "scale_by": 1}},
    }
    source.write_text(json.dumps(graph))
    job = Assignment(
        source, {"images": {"1": "art"}}, {"art": image}, 1, 1, tmp_path / "s", tmp_path / "o", "x"
    )
    outputs = dict.fromkeys(("a.png", "b.png"), image.read_bytes())
    job.controls["frozen"] = ["/1/inputs"]
    assert not _draw_with(tmp_path, monkeypatch, outputs, job).prompts
    job.controls["frozen"] = []
    result = _draw_with(tmp_path, monkeypatch, outputs, job)
    assert result.completed == ["completed"]
    assert result.submissions[0]["uploads"] == {"1": "old.png [output]"}
    assert result.submissions[0]["save_image_inputs"] == {"2": ["art"], "3": []}


def test_undecodable_outputs_are_rejected_by_name_and_valid_siblings_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file with a good header but broken pixels must not count as a completed output."""
    mask = io.BytesIO()
    Image.new("L", (2, 2)).save(mask, format="PNG")
    good = io.BytesIO()
    Image.new("RGB", (2, 2)).save(good, format="PNG")
    broken = {"cut.jpg": _jpeg_cut_short(), "note.txt": b"not an image"}
    valid = {"good.png": good.getvalue(), "mask.png": mask.getvalue()}
    results = _draw_with(tmp_path / "mixed", monkeypatch, valid | broken)
    assert [p.read_bytes() for p in results.files] == list(valid.values())
    assert results.completed == ["completed"]
    assert {d.details["file"] for d in results.diagnostics} == {"4_00001_.png", "5_00001_.png"}

    results = _draw_with(tmp_path / "broken", monkeypatch, broken)
    assert not results.files
    assert results.completed == ["failed"]
    assert {d.details["file"] for d in results.diagnostics} == {"2_00001_.png", "3_00001_.png"}


@pytest.mark.parametrize("stop", ["before_history", "during_history", "no"])
def test_exact_prompt_batch_and_stop_keep_only_fresh_in_place_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop: str
) -> None:
    ctx = project(tmp_path)
    source = tmp_path / "graph.json"
    source.write_text(
        json.dumps({"8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "p"}}})
    )
    image = io.BytesIO()
    Image.new("RGB", (1, 1)).save(image, format="PNG")
    old, first, second, manual = [
        saved(tmp_path, "8", image.getvalue(), counter=i) for i in range(1, 5)
    ]
    directory = tmp_path / "output/Loam/managed/scope"
    expected = [directory / item["filename"] for item in (first, second)]
    job = Assignment(
        source,
        {},
        {},
        1,
        1,
        tmp_path / "s",
        tmp_path / "o",
        "scope",
        prior_outputs=frozenset({directory / old["filename"]}),
    )
    cancelled = []

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return catalog(req)
        if req.url.path == "/prompt":
            if stop == "before_history":
                ctx.stop.set()
            return httpx.Response(200, json={"prompt_id": "mine"})
        if req.url.path == "/api/jobs/mine/cancel":
            cancelled.append(req.url.path)
            return httpx.Response(200)
        assert req.url.path == "/history/mine"
        if stop == "during_history":
            ctx.stop.set()
        batch = [
            old,
            first,
            first,
            second,
            manual | {"type": "temp"},
            manual | {"subfolder": "Trellis/x"},
            manual | {"filename": "../bad.png"},
            {"filename": manual["filename"], "subfolder": manual["subfolder"]},
        ]
        return httpx.Response(
            200, json={"mine": {"outputs": {"8": {"images": batch}, "1": {"images": [manual]}}}}
        )

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("Offline")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    report = Results()
    result = asyncio.run(execute(ctx, job, report))
    assert bool(cancelled) == (stop == "before_history")
    if stop == "no":
        assert report.files == expected and not report.late_files
        assert report.completed == ["completed"]
        assert report.facts[0]["producers"] == {
            p.relative_to(tmp_path).as_posix(): "8" for p in expected
        }
        assert {old["filename"], manual["filename"], "../bad.png"} <= {
            d.details["file"] for d in report.diagnostics
        }
    else:
        assert report.late_files == expected and not report.files and not report.completed
        assert result.diagnostic and result.diagnostic.category == "stop"


def test_unsafe_writers_block_submission(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = project(tmp_path)
    source = tmp_path / "graph.json"
    job = Assignment(source, {}, {}, 1, 1, tmp_path / "s", tmp_path / "o", "scope")

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        assert req.url.path == "/object_info"
        return catalog(req)

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    saver = {"class_type": "SaveImage", "inputs": {"filename_prefix": "p"}}
    for extra in (
        {"class_type": "SaveImage", "inputs": {"filename_prefix": ["3", 0]}},
        {"class_type": "OtherSaver", "inputs": {}},
    ):
        source.write_text(json.dumps({"1": saver, "2": extra}))
        result = asyncio.run(execute(ctx, job, Results()))
        assert result.diagnostic and result.diagnostic.category == "candidate"
    source.write_text(json.dumps({"1": saver}))
    (tmp_path / "output/Loam").symlink_to(tmp_path / "input")
    result = asyncio.run(execute(ctx, job, Results()))
    assert result.diagnostic and result.diagnostic.category == "dependency"


@pytest.mark.parametrize("stop_at", ["submitted", "decode", "history"])
def test_stop_does_not_wait_for_a_stalled_sibling_or_lose_the_verified_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop_at: str
) -> None:
    import threading

    ctx = project(tmp_path)
    source = tmp_path / "graph.json"
    source.write_text(
        json.dumps({"8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "p"}}})
    )
    job = Assignment(source, {}, {}, 1, 1, tmp_path / "s", tmp_path / "o", "scope")
    data = io.BytesIO()
    Image.new("RGB", (1, 1)).save(data, format="PNG")
    batch = [saved(tmp_path, "8", data.getvalue(), counter=i) for i in (1, 2)]
    expected = tmp_path / "output" / batch[0]["subfolder"] / batch[0]["filename"]
    release = threading.Event()
    cancelled = asyncio.Event()
    report = Results()

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return catalog(req)
        if req.url.path == "/prompt":
            if stop_at == "submitted":
                ctx.stop.set()
            return httpx.Response(200, json={"prompt_id": "mine"})
        if req.url.path == "/api/jobs/mine/cancel":
            cancelled.set()
            return httpx.Response(200)
        assert req.url.path == "/history/mine"
        if stop_at == "history" and not cancelled.is_set():
            ctx.stop.set()
            await cancelled.wait()
        return httpx.Response(200, json={"mine": {"outputs": {"8": {"images": batch}}}})

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("Offline")

    async def check() -> None:
        loop = asyncio.get_running_loop()
        original = Image.open

        def slow(path: Path) -> Image.Image:
            if path.name == batch[1]["filename"]:
                if stop_at == "decode":
                    loop.call_soon_threadsafe(ctx.stop.set)
                assert release.wait(3)
            return original(path)

        monkeypatch.setattr(Image, "open", slow)
        try:
            result = await asyncio.wait_for(execute(ctx, job, report), 1)
            assert result.diagnostic and result.diagnostic.category == "stop"
            assert cancelled.is_set() == (stop_at != "decode")
            assert report.late_files == [expected]
            assert not report.files and not report.completed
        finally:
            release.set()

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    monkeypatch.setattr("comfy_opt.render.RENDER_CANCEL_GRACE_SECONDS", 0.1)
    asyncio.run(check())


@pytest.mark.parametrize("scenario", ["queued", "no_reply", "prompt_id"])
def test_waiting_for_prompt_respects_stop_and_queue_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    from datetime import UTC, datetime, timedelta

    ctx = project(tmp_path)
    source = tmp_path / "graph.json"
    source.write_text(
        json.dumps({"8": {"class_type": "SaveImage", "inputs": {"filename_prefix": "p"}}})
    )
    job = Assignment(source, {}, {}, 1, 1, tmp_path / "s", tmp_path / "o", "scope")
    report = Results()
    requests: list[str] = []
    queue: list[bool] = []
    cancelled = asyncio.Event()

    def queued(pending: bool) -> None:
        queue.append(pending)
        # Suspend the long initial budget, then renew with a short execution budget.
        ctx.deadline = None if pending else datetime.now(UTC) + timedelta(seconds=0.1)

    ctx.queued = queued

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        route = req.url.path
        requests.append(route)
        if route == "/object_info":
            return catalog(req)
        if route == "/prompt":
            if scenario == "queued":
                ctx.deadline = datetime.now(UTC) + timedelta(minutes=1)
            else:
                ctx.stop.set()
                if scenario == "no_reply":
                    await cancelled.wait()
            return httpx.Response(200, json={"prompt_id": "mine"})
        if route == "/api/jobs/mine/cancel":
            cancelled.set()
            return httpx.Response(200)
        if route == "/queue":
            state = "queue_running" if queue else "queue_pending"
            return httpx.Response(200, json={state: [[1, "mine"]]})
        assert route == "/history/mine"
        if scenario == "queued" and not cancelled.is_set():
            if False not in queue:
                return httpx.Response(200, json={})
            # A stale timer would leave this read blocked until the test guard.
            await cancelled.wait()
        return httpx.Response(200, json={"mine": {"outputs": {}}})

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("Offline")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    monkeypatch.setattr("comfy_opt.render.RENDER_CANCEL_GRACE_SECONDS", 0.1)
    monkeypatch.setattr("comfy_opt.render.RENDER_POLL_SECONDS", 0)
    result = asyncio.run(asyncio.wait_for(execute(ctx, job, report), 5))
    assert requests.count("/prompt") == 1
    assert requests.count("/api/jobs/mine/cancel") == int(scenario != "no_reply")
    if scenario == "queued":
        assert queue[:2] == [True, False]
        assert result.diagnostic and result.diagnostic.category == "limit"
        assert not report.files and not report.completed
    else:
        assert result.diagnostic and result.diagnostic.category == "stop"
        assert not report.files and not report.completed
        if scenario == "no_reply":
            assert report.submissions[0]["status"] == "unconfirmed"
            assert "unconfirmed" in result.diagnostic.message


def test_last_increment_preserves_wires_and_retains_the_only_valid_draw(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph = {
        "1": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20}},
        "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": "p"}},
    }
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(graph))
    image = io.BytesIO()
    Image.new("RGB", (2, 2)).save(image, format="PNG")
    maximum = 2**64 - 1
    row = {"path": "/1/inputs/seed", "policy": "increment", "start": maximum}
    controls: Object = {"randomness": [row], "frozen": ["/1/inputs/steps"]}
    job = Assignment(source, controls, {}, 2, 1, tmp_path / "s", tmp_path / "o", "scope")
    files = {"image.png": image.getvalue()}
    wire = {"path": "/2/inputs/images", "policy": "fixed", "start": 99}
    controls["randomness"] = [row, wire]
    assert not _draw_with(tmp_path, monkeypatch, files, job).prompts
    controls["randomness"] = [row]
    result = _draw_with(tmp_path, monkeypatch, files, job)
    (prompt,) = result.prompts
    assert prompt["1"]["inputs"] == {"seed": maximum, "steps": 20}
    assert prompt["2"]["inputs"]["images"] == ["1", 0]
    assert result.completed == ["completed"] and len(result.files) == 1
    assert result.limitation and "64-bit" in result.limitation
