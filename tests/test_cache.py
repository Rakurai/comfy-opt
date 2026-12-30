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
