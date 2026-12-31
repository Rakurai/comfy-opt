"""ComfyUI history distinguishes new output from cached branches."""

import asyncio
import io
import json
from pathlib import Path

import httpx
import pytest
from loam.adapter import Assignment, Context, Object, ProgressStage
from loam.models import Diagnostic
from PIL import Image

from comfy_opt.render import execute


class Results:
    def __init__(self) -> None:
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

    async def output(self, draw: int, path: Path, media_type: str) -> None:
        self.files.append(path)

    async def finished(
        self, draw: int, outcome: str, facts: Object, diagnostics: list[Diagnostic]
    ) -> None:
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
                            k: {"images": [{"filename": k + ".png", "type": "output"}]}
                            for k in ("2", "3")
                        },
                    }
                },
            )
        assert req.url.path == "/view"
        return httpx.Response(200, content=image.getvalue())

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
        ctx = Context({}, [], [], {}, None, asyncio.Event())
        results = Results()
        done = asyncio.run(execute(ctx, job, results))
        (evidence,) = results.submissions
        assert json.loads((job.submitted_dir / evidence["file"]).read_text()) == requests[-1]
        assert requests[-1]["1"]["inputs"]["seed"] == 9007199254740993
        assert len(results.files) == [2, 2, 0, 1][i]
        assert results.completed == ([] if i == 2 else ["completed"])
        if i >= 2:
            assert "cached" in str(done.limitation)
        if i == 3:
            assert results.files[0].name.endswith("3.png")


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
        str(i): {"images": [{"filename": name, "type": "output"}]}
        for i, name in enumerate(files, start=2)
    }

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/upload/image":
            return httpx.Response(200, json={"name": "uploaded.png"})
        if req.url.path == "/prompt":
            return httpx.Response(200, json={"prompt_id": "job"})
        if req.url.path == "/history/job":
            done = {"status": {"completed": True}, "outputs": outputs}
            return httpx.Response(200, json={"job": done})
        return httpx.Response(200, content=files[req.url.params["filename"]])

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("No WebSocket")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    results = Results()
    asyncio.run(execute(Context({}, [], [], {}, None, asyncio.Event()), job, results))
    return results


def test_submitted_links_distinguish_direct_copy_from_disconnected_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    image = tmp_path / "input.png"
    Image.new("RGB", (2, 2)).save(image)
    source = tmp_path / "workflow.json"
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "input.png"}},
        "2": {"class_type": "SaveImage", "inputs": {"images": ["5", 0]}},
        "3": {"class_type": "SaveImage", "inputs": {"images": ["4", 0]}},
        "4": {"class_type": "EmptyImage", "inputs": {}},
        "5": {"class_type": "ImageScaleBy", "inputs": {"image": ["1", 0], "scale_by": 1}},
    }
    source.write_text(json.dumps(graph))
    job = Assignment(
        source, {"images": {"1": "art"}}, {"art": image}, 1, 1, tmp_path / "s", tmp_path / "o", "x"
    )
    outputs = dict.fromkeys(("a.png", "b.png"), image.read_bytes())
    result = _draw_with(tmp_path, monkeypatch, outputs, job)
    assert result.completed == ["completed"]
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
    assert {d.details["file"] for d in results.diagnostics} == set(broken)

    results = _draw_with(tmp_path / "broken", monkeypatch, broken)
    assert not results.files
    assert results.completed == ["failed"]
    assert len(results.diagnostics) == 2
