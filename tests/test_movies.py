"""Original media, presentation timestamps and required delivery are separate facts."""

import asyncio
import io
import json
import threading
from pathlib import Path

import httpx
import pytest
from loam.adapter import Assignment, Basis, MediaFrameError, Object
from PIL import Image

from comfy_opt.adapter import ComfyOpt
from comfy_opt.movies import inspect_media, media_frame, validate_movie
from comfy_opt.shared import media_controls

from .shared import project, saved
from .test_cache import Results


def _movie(
    path: Path, codec: str = "libx264", *, sound: bool = False, rate: int = 12, frames: int = 24
) -> Path:
    av = pytest.importorskip("av")
    with av.open(str(path), "w", format="mp4", options={"movflags": "faststart"}) as out:
        stream = out.add_stream(codec, rate=rate)
        stream.codec_context.width = 64
        stream.codec_context.height = 48
        if sound:
            audio = out.add_stream("aac", rate=44100)
            audio.codec_context.layout = "mono"
            silence = av.AudioFrame(format="s16", layout="mono", samples=1024)
            silence.planes[0].update(bytes(2048))
            silence.sample_rate = 44100
            silence.pts = 0
            out.mux(audio.encode(silence))
            out.mux(audio.encode())
        for i in range(frames):
            frame = av.VideoFrame.from_image(Image.new("RGB", (64, 48), (i * 10 % 256, 50, 100)))
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    return path


def test_probe_seek_and_validate_use_content_and_presented_time(tmp_path: Path) -> None:
    path = _movie(tmp_path / "photo.jpg")
    facts = asyncio.run(inspect_media(path))
    assert facts.kind == "video" and facts.duration_seconds == 2 and facts.frame_count is None
    result = asyncio.run(media_frame(path, 1.04))
    assert result.time_seconds == 1 and result.pts > 0
    with Image.open(io.BytesIO(result.content)) as sample:
        pixel = sample.getpixel((10, 10))
        assert isinstance(pixel, tuple) and abs(pixel[0] - 120) < 7
    with pytest.raises(MediaFrameError) as error:
        asyncio.run(media_frame(path, 2))
    assert error.value.issue == "unsupported"
    stop = asyncio.Event()
    stop.set()
    assert asyncio.run(validate_movie(path, stop)).issue == "cancelled"
    path.write_bytes(path.read_bytes()[:-60])
    assert asyncio.run(validate_movie(path, asyncio.Event())).issue == "corrupt"
    other = _movie(tmp_path / "other.mp4", "mpeg4")
    assert asyncio.run(inspect_media(other)).issue == "unsupported"


def test_single_frame_movie_keeps_its_verified_count_and_duration(tmp_path: Path) -> None:
    clip = _movie(tmp_path / "single.mp4", frames=1)
    facts = asyncio.run(validate_movie(clip, asyncio.Event()))
    assert facts.issue is None and facts.frame_count == 1
    assert facts.duration_seconds == pytest.approx(1 / 12)


def _combo(name: str, children: Object) -> list[object]:
    return ["COMFY_DYNAMICCOMBO_V3", {"options": [{"key": name, "inputs": {"required": children}}]}]


def _schema() -> Object:
    codec = _combo("h264", {"encoding": _combo("auto", {})})
    fields: Object = {
        "LoadVideo": {"file": ["COMBO", {"options": [], "video_upload": True}]},
        "Video Slice": {
            "video": ["VIDEO"],
            "start_time": ["FLOAT"],
            "duration": ["FLOAT"],
            "strict_duration": ["BOOLEAN"],
        },
        "SaveVideo": {
            "video": ["VIDEO"],
            "filename_prefix": ["STRING"],
            "format": _combo("mp4", {"codec": codec}),
        },
        "SaveImage": {"images": ["IMAGE"], "filename_prefix": ["STRING"]},
    }
    return {
        key: {
            "input": {"required": value},
            "output": ["VIDEO"],
            "output_name": ["VIDEO"],
            "output_node": key.startswith("Save"),
        }
        for key, value in fields.items()
    }


def _graph() -> Object:
    return {
        "1": {"class_type": "LoadVideo", "inputs": {"file": "clip.mp4 [output]"}},
        "2": {
            "class_type": "Video Slice",
            "inputs": {
                "video": ["1", 0],
                "start_time": 1.25,
                "duration": 0.5,
                "strict_duration": True,
            },
        },
        "3": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["2", 0],
                "filename_prefix": "movie",
                "format": "mp4",
                "format.codec": "h264",
                "format.codec.encoding": "auto",
            },
        },
    }


def test_annotated_copy_and_hidden_default_preserve_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = ComfyOpt()
    ctx = project(tmp_path, tmp_path / "capture")
    source = tmp_path / "graph.json"
    graph = _graph()
    source.write_text(json.dumps(graph))
    movie = _movie(tmp_path / "output/clip.mp4")

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        assert req.url.path == "/object_info"
        return httpx.Response(200, request=req, json=_schema())

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    review = asyncio.run(adapter.prepare(ctx, source))
    assert review.artifact and not review.unresolved and review.inputs == {"1": movie}
    assert review.controls["slots"] == [
        {"node": "1", "widget": "file", "kind": "video", "binding": "1"}
    ]
    assert review.controls["savers"] == [{"node": "3", "kind": "video", "minimum": 1}]
    ctx.inputs = review.inputs
    dest = tmp_path / "workspace.json"
    ctx.write_paths = [dest]
    asyncio.run(adapter.editable_copy(ctx, review.artifact, [], review.controls))
    codec = "auto"

    async def convert(ui: Object, url: str, warnings: list[str]) -> Object:
        assert ui["nodes"][0]["widgets_values"] == ["clip.mp4 [output]"]
        widgets = ui["nodes"][2]["widgets_values"]
        assert widgets == ["Trellis/workspace/preview", "mp4", "h264", "auto"]
        converted = _graph()
        converted["3"]["inputs"].update(filename_prefix=widgets[0], codec=codec)
        return converted

    monkeypatch.setattr("comfy_opt.prepare.convert", convert)
    basis = Basis(review.artifact, review.controls)
    back = asyncio.run(adapter.prepare(project(tmp_path, tmp_path / "return"), dest, basis))
    assert back.artifact and json.loads(back.artifact.read_text()) == graph
    assert back.inputs == review.inputs and back.controls == review.controls
    codec = "av1"
    assert not asyncio.run(
        adapter.prepare(project(tmp_path, tmp_path / "bad"), dest, basis)
    ).artifact


@pytest.mark.parametrize(
    ("legacy", "prompt_codec", "accepted"),
    [("auto", "auto", True), ("auto", "av1", False), ("av1", "auto", False)],
)
def test_installed_resave_with_legacy_codec_widget_prepares(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy: str, prompt_codec: str, accepted: bool
) -> None:
    ctx = project(tmp_path, tmp_path / "capture")
    _movie(tmp_path / "output/clip.mp4")
    layout = {
        "nodes": [
            {"id": 1, "type": "LoadVideo", "widgets_values": ["clip.mp4 [output]", "image"]},
            {"id": 2, "type": "Video Slice", "widgets_values": [1.25, 0.5, True]},
            {
                "id": 3,
                "type": "SaveVideo",
                "widgets_values": ["movie", "mp4", "h264", "auto", legacy],
            },
        ],
        "links": [[1, 1, 0, 2, 0, "VIDEO"], [2, 2, 0, 3, 0, "VIDEO"]],
    }
    source = tmp_path / "graph.json"
    source.write_text(json.dumps(layout))

    async def convert(ui: Object, url: str, warnings: list[str]) -> Object:
        converted = _graph()
        converted["3"]["inputs"]["codec"] = prompt_codec
        return converted

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        return httpx.Response(200, request=req, json=_schema())

    monkeypatch.setattr("comfy_opt.prepare.convert", convert)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    review = asyncio.run(ComfyOpt().prepare(ctx, source))
    assert bool(review.artifact) is accepted
    if accepted:
        assert review.artifact and not review.unresolved
        assert json.loads(review.artifact.read_text()) == _graph()
    else:
        assert "lost settings" in review.unresolved[0]["message"]


@pytest.mark.parametrize(
    "scenario", ["mixed", "bad", "cached", "partial", "ambiguous", "poster", "stop"]
)
def test_only_managed_originals_satisfy_savers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    ctx = project(tmp_path)
    movie = _movie(tmp_path / "output/clip.mp4")
    graph = _graph()
    if scenario != "poster":
        graph["4"] = {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "still", "images": ["5", 0]},
        }
    source = tmp_path / "graph.json"
    source.write_text(json.dumps(graph))
    job = Assignment(
        source,
        media_controls(graph, {"1": "clip"}),
        {"clip": movie},
        1,
        1,
        tmp_path / "s",
        tmp_path / "o",
        "scope",
    )
    report = Results()

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return httpx.Response(200, request=req, json=_schema())
        if req.url.path == "/prompt":
            submitted = json.loads(req.content)["prompt"]
            assert submitted["1"]["inputs"]["file"] == "clip.mp4 [output]"
            assert submitted["3"]["inputs"]["filename_prefix"] == "Loam/managed/scope/3"
            return httpx.Response(200, json={"prompt_id": "job"})
        assert req.url.path == "/history/job"
        data = io.BytesIO()
        Image.new("RGB", (2, 2)).save(data, format="PNG")
        poster = saved(tmp_path, "3", data.getvalue())
        item = poster | {"filename": "3_00001_.mp4"}
        folder = tmp_path / "output" / item["subfolder"]
        (folder / item["filename"]).write_bytes(
            movie.read_bytes()[:-60] if scenario in ("bad", "poster") else movie.read_bytes()
        )
        outputs: Object = {"3": {"images": [item, poster], "gifs": [item]}}
        if scenario == "ambiguous":
            extra = item | {"filename": "3_00002_.mp4"}
            (folder / extra["filename"]).write_bytes(movie.read_bytes())
            outputs["3"]["gifs"].append(extra)
        if scenario != "poster":
            outputs["4"] = {
                "images": [saved(tmp_path, "4", data.getvalue(), counter=i) for i in (1, 2)]
            }
        if scenario == "stop":
            outputs = {"4": outputs["4"], "3": outputs["3"]}
        cached = {"cached": ["3", "4"], "partial": ["3"]}.get(scenario, [])
        return httpx.Response(
            200,
            json={
                "job": {
                    "outputs": outputs,
                    "status": {
                        "completed": True,
                        "messages": [["execution_cached", {"nodes": cached}]],
                    },
                }
            },
        )

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("offline")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    if scenario == "stop":
        release = threading.Event()
        original = Path.is_file
        monkeypatch.setattr("comfy_opt.render.RENDER_CANCEL_GRACE_SECONDS", 0.1)

        async def check() -> None:
            loop = asyncio.get_running_loop()

            def stalled(path: Path) -> bool:
                if path.name == "3_00001_.mp4":
                    loop.call_soon_threadsafe(ctx.stop.set)
                    assert release.wait(5)
                return original(path)

            monkeypatch.setattr(Path, "is_file", stalled)
            try:
                result = await asyncio.wait_for(ComfyOpt().execute(ctx, job, report), 3)
                assert result.diagnostic and result.diagnostic.category == "stop"
                assert [p.name for p in report.late_files] == ["4_00001_.png", "4_00002_.png"]
                assert not report.files and not report.completed
            finally:
                release.set()

        asyncio.run(check())
        return
    result = asyncio.run(ComfyOpt().execute(ctx, job, report))
    assert result.diagnostic is None
    assert report.completed == (
        [] if scenario == "cached" else ["completed" if scenario == "mixed" else "failed"]
    )
    expected = [] if scenario in ("poster", "cached") else ["4_00001_.png", "4_00002_.png"]
    if scenario == "mixed":
        expected.append("3_00001_.mp4")
    assert sorted(path.name for path in report.files) == sorted(expected)
    if scenario == "mixed":
        verified = report.facts[0]["media"]["output/Loam/managed/scope/3_00001_.mp4"]
        assert verified["codec"] == "h264" and verified["frame_count"] == 24
    elif scenario != "cached":
        assert report.facts[0]["missing_savers"] == ["3"]
    if scenario in ("ambiguous", "bad"):
        issue = "unsupported" if scenario == "ambiguous" else "corrupt"
        assert any(
            d.category == "other" and d.details.get("issue") == issue for d in report.diagnostics
        )
        assert all(d.category != "candidate" for d in report.diagnostics)


def test_sound_is_preserved_for_inspection_and_refused_for_processing(tmp_path: Path) -> None:
    clip = _movie(tmp_path / "sound.mp4", sound=True)
    assert asyncio.run(inspect_media(clip)).has_audio
    assert asyncio.run(validate_movie(clip, asyncio.Event())).issue == "unsupported"


def test_missing_optional_decoder_allows_still_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    clip = tmp_path / "movie"
    clip.write_bytes(b"\x00\x00\x00\x18ftypisom")
    still = tmp_path / "still.png"
    Image.new("RGB", (2, 2)).save(still)
    monkeypatch.setitem(sys.modules, "av", None)
    assert asyncio.run(inspect_media(clip)).issue == "decoder"
    assert asyncio.run(inspect_media(still)).kind == "image"


def test_generated_frames_still_require_a_movie_decoder_before_submission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "av", None)
    graph = {"2": {"class_type": "CreateVideo", "inputs": {}}, "3": _graph()["3"]}
    source = tmp_path / "graph.json"
    source.write_text(json.dumps(graph))
    job = Assignment(
        source, media_controls(graph, {}), {}, 1, 1, tmp_path / "s", tmp_path / "o", "scope"
    )

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        assert req.url.path == "/object_info"
        return httpx.Response(200, request=req, json=_schema() | {"CreateVideo": {}})

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    report = Results()
    result = asyncio.run(ComfyOpt().execute(project(tmp_path), job, report))
    assert not report.submissions and result.diagnostic and "PyAV" in result.diagnostic.message
    assert (
        result.diagnostic.category == "dependency"
        and result.diagnostic.details["issue"] == "decoder"
    )


@pytest.mark.parametrize("directory", [False, True])
def test_movie_requires_saved_workflow_even_when_disguised(tmp_path: Path, directory: bool) -> None:
    source = tmp_path / "source"
    source.mkdir()
    clip = source / ("workflow.json" if directory else "movie.mp4")
    clip.write_bytes(b"\0\0\0\x18ftypisom")
    ctx = project(tmp_path, tmp_path / "capture")
    review = asyncio.run(ComfyOpt().prepare(ctx, source if directory else clip))
    assert not review.artifact and "saved workflow" in review.unresolved[0]["message"]


def test_original_unavailable_and_decoder_faults_are_not_corruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip = tmp_path / "gone.mp4"
    assert asyncio.run(inspect_media(clip)).issue == "unavailable"
    av = pytest.importorskip("av")
    _movie(clip)

    def unavailable(*args: object, **kwargs: object) -> None:
        raise av.error.DecoderNotFoundError(1, "private filename")

    monkeypatch.setattr(av, "open", unavailable)
    with pytest.raises(MediaFrameError) as failure:
        asyncio.run(media_frame(clip, 0))
    assert failure.value.issue == "decoder" and "private" not in str(failure.value)

    def broken(*args: object, **kwargs: object) -> None:
        raise TypeError("decoder integration bug")

    monkeypatch.setattr(av, "open", broken)
    with pytest.raises(TypeError):
        asyncio.run(inspect_media(clip))


def test_overlong_movie_keeps_measured_metadata(tmp_path: Path) -> None:
    facts = asyncio.run(inspect_media(_movie(tmp_path / "long.mp4", rate=1, frames=31)))
    assert facts.issue == "limit"
    assert (facts.width, facts.height, facts.duration_seconds, facts.codec, facts.has_audio) == (
        64,
        48,
        31,
        "h264",
        False,
    )


def test_stop_while_waiting_for_decoder_capacity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    av = pytest.importorskip("av")
    clip = _movie(tmp_path / "clip.mp4")
    original = av.open

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        opened: asyncio.Queue[None] = asyncio.Queue()
        release = threading.Event()
        waiting = asyncio.Event()

        def hold(*args: object, **kwargs: object) -> object:
            loop.call_soon_threadsafe(opened.put_nowait, None)
            assert release.wait(5)
            return original(*args, **kwargs)

        class StopSignal(asyncio.Event):
            def is_set(self) -> bool:
                stopped = super().is_set()
                loop.call_soon_threadsafe(waiting.set)
                return stopped

        monkeypatch.setattr(av, "open", hold)
        active = [asyncio.create_task(inspect_media(clip)) for _ in range(2)]
        try:
            for _ in active:
                await opened.get()
            stop = StopSignal()
            pending = asyncio.create_task(validate_movie(clip, stop))
            await waiting.wait()
            stop.set()
            assert (await pending).issue == "cancelled"
        finally:
            release.set()
            await asyncio.gather(*active)

    asyncio.run(asyncio.wait_for(scenario(), 4))


@pytest.mark.parametrize("prior_success", [False, True])
def test_unavailable_decoder_stops_further_movie_draws(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prior_success: bool
) -> None:
    import sys

    ctx = project(tmp_path)
    movie = _movie(tmp_path / "clip.mp4")
    graph = {
        "1": {"class_type": "KSampler", "inputs": {"seed": 1}},
        "2": {"class_type": "CreateVideo", "inputs": {"images": ["1", 0]}},
        "3": _graph()["3"],
    }
    source = tmp_path / "graph.json"
    source.write_text(json.dumps(graph))
    controls = media_controls(graph, {})
    controls["randomness"] = [{"path": "/1/inputs/seed", "policy": "increment", "start": 1}]
    job = Assignment(source, controls, {}, 3, 1, tmp_path / "s", tmp_path / "o", "scope")
    report = Results()
    prompts: list[int] = []

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if req.url.path == "/object_info":
            return httpx.Response(
                200, request=req, json=_schema() | {"CreateVideo": {}, "KSampler": {}}
            )
        if req.url.path == "/prompt":
            prompts.append(json.loads(req.content)["prompt"]["1"]["inputs"]["seed"])
            return httpx.Response(200, json={"prompt_id": "job"})
        assert req.url.path == "/history/job"
        if not prior_success or len(prompts) > 1:
            monkeypatch.setitem(sys.modules, "av", None)
        folder = "Loam/managed/scope"
        path = tmp_path / "output" / folder / f"3_{len(prompts):05d}_.mp4"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(movie.read_bytes())
        item = {"filename": path.name, "subfolder": folder, "type": "output"}
        return httpx.Response(200, json={"job": {"outputs": {"3": {"images": [item]}}}})

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("offline")

    monkeypatch.setattr("comfy_opt.progress.connect", offline)
    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    result = asyncio.run(ComfyOpt().execute(ctx, job, report))
    assert result.diagnostic is None
    assert prompts == ([1, 2] if prior_success else [1])
    assert report.completed == (["completed", "failed"] if prior_success else ["failed"])
    assert any(
        d.category == "dependency" and d.details.get("issue") == "decoder"
        for d in report.diagnostics
    )


def _stamped(path: Path, steps: list[int], last: int | None = None) -> Path:
    """A 16 fps clip with presentation steps in 1/16000 ticks and an optional last duration."""
    from fractions import Fraction

    av = pytest.importorskip("av")
    with av.open(str(path), "w", format="mp4", options={"movflags": "faststart"}) as out:
        stream = out.add_stream("libx264", rate=16, options={"bf": "0"})
        stream.codec_context.width = 64
        stream.codec_context.height = 48
        stream.codec_context.time_base = Fraction(1, 16000)
        stream.time_base = Fraction(1, 16000)
        pts = 0
        packets = []
        for i, step in enumerate([0, *steps]):
            pts += step
            frame = av.VideoFrame.from_image(Image.new("RGB", (64, 48), (i * 7 % 256, 50, 100)))
            frame.pts = pts
            frame.time_base = Fraction(1, 16000)
            packets += stream.encode(frame)
        packets += stream.encode()
        if last is not None:
            packets[-1].duration = last
        out.mux(packets)
    return path


@pytest.mark.parametrize(
    ("steps", "issue"),
    [
        ([1008, 992] * 16, None),  # muxer quantization of 16 fps
        ([1000] * 15 + [1100] * 17, "unsupported"),  # the rate changes part way
        ([1000] * 16 + [2000] + [1000] * 15, "unsupported"),  # a dropped frame
        ([500, 1500] * 16, "unsupported"),  # variable rate
        ([1040, 960] * 16, "unsupported"),  # 2.5 ms jitter, under 5% of a 62.5 ms period
        ([1000 + 200 * (i % 2) for i in range(32)], "unsupported"),  # beyond quantization
    ],
)
def test_constant_rate_tolerates_timestamp_quantization_only(
    tmp_path: Path, steps: list[int], issue: str | None
) -> None:
    path = _stamped(tmp_path / "clip.mp4", steps)
    facts = asyncio.run(validate_movie(path, asyncio.Event()))
    assert facts.issue == issue
    if issue is None:
        assert asyncio.run(inspect_media(path)).issue is None
        assert asyncio.run(media_frame(path, 1.0)).time_seconds == pytest.approx(1.0, abs=0.001)


@pytest.mark.parametrize(
    ("last", "issue"),
    [
        (976, None),  # stream duration 1.5 ms short of the last frame plus a period
        (1000, None),
        (1100, "corrupt"),  # a last frame held far longer than a period
    ],
)
def test_stream_duration_rounding_is_bounded_at_the_end(
    tmp_path: Path, last: int, issue: str | None
) -> None:
    path = _stamped(tmp_path / "clip.mp4", [1008, 992] * 16, last)
    facts = asyncio.run(validate_movie(path, asyncio.Event()))
    assert facts.issue == issue
    if issue is None:
        assert asyncio.run(inspect_media(path)).issue is None
        assert asyncio.run(media_frame(path, 2.0)).time_seconds == pytest.approx(2.0, abs=0.001)


def test_quantized_movie_is_still_checked_for_corruption(tmp_path: Path) -> None:
    path = _stamped(tmp_path / "clip.mp4", [1008, 992] * 16)
    path.write_bytes(path.read_bytes()[:-60])
    assert asyncio.run(validate_movie(path, asyncio.Event())).issue == "corrupt"


def test_loader_with_consumers_but_no_path_to_a_saver_warns_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        return httpx.Response(200, request=req, json=_schema())

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    adapter = ComfyOpt()
    ctx = project(tmp_path, tmp_path / "capture")
    _movie(tmp_path / "output/clip.mp4")
    _movie(tmp_path / "input/second.mp4")
    graph = _graph()
    graph["extra"] = {"class_type": "LoadVideo", "inputs": {"file": "second.mp4"}}
    graph["slice"] = {
        "class_type": "Video Slice",
        "inputs": {**graph["2"]["inputs"], "video": ["extra", 0]},
    }
    source = tmp_path / "graph.json"
    source.write_text(json.dumps(graph))
    review = asyncio.run(adapter.prepare(ctx, source))
    assert review.artifact and not review.unresolved
    assert len(review.warnings) == 1 and "extra" in review.warnings[0]
    ctx.inputs = review.inputs
    result = asyncio.run(adapter.validate(ctx, review.artifact, None, review.controls))
    assert not result.diagnostics and result.warnings == review.warnings

    # Both loaders now use the same source, but only one route reaches a saver.
    shared = {
        **review.controls,
        "slots": [dict(slot, binding="1") for slot in review.controls["slots"]],
    }
    result = asyncio.run(adapter.validate(ctx, review.artifact, None, shared))
    assert not result.diagnostics
    assert len(result.warnings) == 1 and "extra" in result.warnings[0]

    graph["second_saver"] = {
        "class_type": "SaveVideo",
        "inputs": {**graph["3"]["inputs"], "video": ["slice", 0]},
    }
    source.write_text(json.dumps(graph))
    connected = asyncio.run(adapter.prepare(ctx, source))
    assert connected.artifact and not connected.warnings
