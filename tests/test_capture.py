"""A selected preview is independent of both the canvas and the mutable image."""

import asyncio
import json
import shutil
from email.parser import BytesParser
from pathlib import Path

import httpx
import pytest
from loam.adapter import Basis, Context, Object
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from comfy_opt.adapter import ComfyOpt


def test_review_uses_the_retained_preview_and_keeps_original_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph = {"3": {"class_type": "KSampler", "inputs": {"seed": 22}}}
    parent = tmp_path / "workflow.json"
    parent.write_text(json.dumps(graph))
    policy = {"path": "/3/inputs/seed", "start": 22, "policy": "increment"}
    basis = Basis(parent, {"randomness": [policy]})
    preview = tmp_path / "sample.png"
    meta = PngInfo()
    meta.add_text("workflow", json.dumps({"nodes": [{"id": 3, "widgets_values": [99]}]}))
    meta.add_text("prompt", json.dumps({"3": {"class_type": "KSampler", "inputs": {"seed": 23}}}))
    Image.new("RGB", (1, 1)).save(preview, pnginfo=meta)
    ctx = Context(
        {"comfyui_url": "http://127.0.0.1:1"}, [], [tmp_path / "capture"], {}, None, asyncio.Event()
    )
    # A new preview replaces the live path as capture starts.
    replacement = tmp_path / "later.png"
    meta = PngInfo()
    meta.add_text("prompt", json.dumps({"3": {"class_type": "KSampler", "inputs": {"seed": 24}}}))
    Image.new("RGB", (1, 1), "blue").save(replacement, pnginfo=meta)
    copy_file = shutil.copyfile

    def replace_and_copy(src: Path, dst: Path) -> None:
        replacement.replace(preview)
        copy_file(src, dst)

    monkeypatch.setattr(shutil, "copyfile", replace_and_copy)
    adapter = ComfyOpt()
    result = asyncio.run(adapter.prepare(ctx, preview, basis))
    preview.unlink()
    assert result.artifact
    reference = next(c.path for c in result.companions if c.role == "reference_image")
    with Image.open(reference) as image:
        prompt = json.loads(image.info["prompt"])
    assert prompt["3"]["inputs"]["seed"] in (23, 24)
    assert json.loads(result.artifact.read_text()) == prompt
    assert result.controls["randomness"] == [policy | {"start": prompt["3"]["inputs"]["seed"]}]
    assert not result.unresolved
    assert adapter.check_request("change", {"review_controls": result.controls, "controls": {}}, {})
    assert json.loads(parent.read_text()) == graph


def test_unknown_seed_blocks_review_and_image_loader_needs_binding(tmp_path: Path) -> None:
    path = tmp_path / "graph.json"
    graph = {
        "1": {"class_type": "Unknown", "inputs": {}},
        "2": {"class_type": "KSampler", "inputs": {"seed": ["1", 0]}},
        "3": {"class_type": "LoadImage", "inputs": {"image": "source.png"}},
    }
    ctx = Context(
        {"comfyui_url": "http://127.0.0.1:1"}, [], [tmp_path / "capture"], {}, None, asyncio.Event()
    )
    adapter = ComfyOpt()
    path.write_text(json.dumps(graph))
    failed = asyncio.run(adapter.prepare(ctx, path, None))
    assert failed.artifact is None
    assert any("/2/inputs/seed" in item["message"] for item in failed.unresolved)
    graph["2"]["inputs"] = {"seed": 9007199254740993}
    path.write_text(json.dumps(graph))
    valid = asyncio.run(adapter.prepare(ctx, path, None))
    assert valid.artifact and valid.controls["randomness"][0]["start"] == 9007199254740993
    missing = next(item for item in valid.unresolved if item["field"] == "inputs.3")
    assert "LoadImage node 3" in missing["message"]
    assert missing["message"] not in valid.warnings

    basis = Basis(path, {"images": {"3": "portrait"}})
    inherited = asyncio.run(adapter.prepare(ctx, path, basis))
    assert inherited.controls["images"] == {"3": "portrait"}
    issue = next(i for i in inherited.unresolved if i["field"] == "inputs.portrait")
    assert "portrait" in issue["message"] and "source.png" in issue["message"]


def _serve(monkeypatch: pytest.MonkeyPatch, input_dir: Path, upload_status: int = 200) -> list[str]:
    """Fake ComfyUI: store uploads in its input folder, serve one LoadImage definition."""
    calls: list[str] = []

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        calls.append(req.url.path)
        if req.url.path == "/upload/image":
            header = f"Content-Type: {req.headers['content-type']}\r\n\r\n".encode()
            message = BytesParser().parsebytes(header + await req.aread())
            (part,) = [p for p in message.walk() if p.get_filename()]
            name = part.get_filename()
            data = part.get_payload(decode=True)
            assert name and isinstance(data, bytes)
            if upload_status == 200:
                (input_dir / name).write_bytes(data)
            return httpx.Response(upload_status, json={"name": name})
        assert req.url.path == "/object_info"
        load = {
            "input": {"required": {"image": [["x.png"], {"image_upload": True}]}},
            "output": ["IMAGE", "MASK"],
            "output_name": ["IMAGE", "MASK"],
        }
        return httpx.Response(200, json={"LoadImage": load}, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    return calls


def _copy(tmp_path: Path, inputs: dict[str, Path], dest: Path) -> list[str]:
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "photo.png"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "photo.png"}},
    }
    artifact = tmp_path / "workflow.json"
    artifact.write_text(json.dumps(graph))
    controls = {
        "randomness": [],
        "frozen": ["/1/inputs/image"],
        "images": {"1": "front", "2": "side"},
    }
    ctx = Context({}, [], [dest], {}, None, asyncio.Event(), inputs=dict(inputs))
    return asyncio.run(ComfyOpt().editable_copy(ctx, artifact, [], controls))


def test_editable_copy_stages_each_bound_photo_before_node_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two loaders that name photo.png keep their own supplied files and stay discoverable."""
    folders = {"front": tmp_path / "a", "side": tmp_path / "b"}
    for label, folder in folders.items():
        folder.mkdir()
        Image.new("RGB", (4, 4), "red" if label == "front" else "blue").save(folder / "photo.png")
    inputs = {label: folder / "photo.png" for label, folder in folders.items()}
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    calls = _serve(monkeypatch, input_dir)
    dest = tmp_path / "Trellis" / "copy.json"
    limitations = _copy(tmp_path, inputs, dest)
    assert any("/1/inputs/image" in issue for issue in limitations)

    assert calls == ["/upload/image", "/upload/image", "/object_info"]
    nodes = {n["id"]: n for n in json.loads(dest.read_text())["nodes"]}
    names = [nodes[1]["widgets_values"][0], nodes[2]["widgets_values"][0]]
    assert names[0] != names[1]
    assert [(input_dir / n).read_bytes() for n in names] == [
        p.read_bytes() for p in inputs.values()
    ]
    # Publishing a preview of the copy resolves the staged files through the input folder.
    staged = {
        k: {"class_type": "LoadImage", "inputs": {"image": n}}
        for k, n in zip("12", names, strict=True)
    }
    source = tmp_path / "preview.png"
    meta = PngInfo()
    meta.add_text("prompt", json.dumps(staged))
    Image.new("RGB", (4, 4)).save(source, pnginfo=meta)
    settings = {"input_dir": str(input_dir), "comfyui_url": "http://127.0.0.1:1"}
    ctx = Context(settings, [], [tmp_path / "c"], {}, None, asyncio.Event())
    result = asyncio.run(ComfyOpt().prepare(ctx, source, None))
    assert not result.unresolved
    assert result.inputs == {"1": input_dir / names[0], "2": input_dir / names[1]}

    # Reusing one parent binding for both would silently overwrite the first photo.
    basis = Basis(tmp_path / "workflow.json", {"images": {"1": "front", "2": "front"}})
    conflict = asyncio.run(ComfyOpt().prepare(ctx, source, basis))
    assert conflict.artifact is None
    assert any("front" in item["message"] for item in conflict.unresolved)


def test_editable_copy_reports_missing_or_refused_photos_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    present = tmp_path / "photo.png"
    present.write_bytes(b"x")
    dest = tmp_path / "Trellis" / "copy.json"
    _serve(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="gone.png.*side.*missing"):
        _copy(tmp_path, {"front": present, "side": tmp_path / "gone.png"}, dest)
    with pytest.raises(ValueError, match="side"):
        _copy(tmp_path, {"front": present}, dest)
    _serve(monkeypatch, tmp_path, upload_status=400)
    with pytest.raises(ValueError, match="refused the upload"):
        _copy(tmp_path, {"front": present, "side": present}, dest)
    assert not dest.exists()


def test_saved_widgets_keep_exact_integers_across_javascript_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = 2**53 + 1
    source = tmp_path / "canvas.json"
    layout = {
        "nodes": [
            {"id": 1, "type": "KSampler", "widgets_values": [seed, "fixed", 3]},
            {"id": 2, "type": "KSampler", "widgets_values": [2**64 - 1, "fixed", 4]},
            {"id": 3, "type": "CLIPTextEncode", "widgets_values": [str(seed)]},
        ],
        "links": [],
    }
    source.write_text(json.dumps(layout))

    async def strip(ui: Object, url: str, warnings: list[str]) -> Object:
        nodes = json.loads(json.dumps(ui), parse_int=lambda s: int(float(s)))["nodes"]
        return {
            str(n["id"]): {
                "class_type": n["type"],
                "inputs": {"seed" if n["type"] == "KSampler" else "text": n["widgets_values"][0]},
            }
            for n in nodes
        }

    monkeypatch.setattr("comfy_opt.prepare.convert", strip)
    capture = tmp_path / "review"
    ctx = Context({"comfyui_url": "http://127.0.0.1:1"}, [], [capture], {}, None, asyncio.Event())
    result = asyncio.run(ComfyOpt().prepare(ctx, source))
    assert result.artifact
    graph = json.loads(result.artifact.read_text())
    assert graph["1"]["inputs"]["seed"] == seed
    assert graph["2"]["inputs"]["seed"] == 2**64 - 1
    assert graph["3"]["inputs"]["text"] == str(seed)
    assert [r["start"] for r in result.controls["randomness"]] == [seed, 2**64 - 1]
    assert json.loads((capture / "layout.json").read_text()) == layout
