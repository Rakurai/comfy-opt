"""Capture the reviewed graph and retain shared photos in place."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from loam.adapter import Basis, Object
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from comfy_opt.adapter import ComfyOpt

from .shared import project


def test_review_uses_the_retained_preview_and_keeps_original_policy(tmp_path: Path) -> None:
    graph = {"3": {"class_type": "KSampler", "inputs": {"seed": 22}}}
    parent = tmp_path / "workflow.json"
    parent.write_text(json.dumps(graph))
    policy = {"path": "/3/inputs/seed", "start": 22, "policy": "increment"}
    basis = Basis(parent, {"randomness": [policy]})
    ctx = project(tmp_path, tmp_path / "capture")
    preview = tmp_path / "output/sample.png"
    meta = PngInfo()
    meta.add_text("workflow", json.dumps({"nodes": [{"id": 3, "widgets_values": [99]}]}))
    meta.add_text("prompt", json.dumps({"3": {"class_type": "KSampler", "inputs": {"seed": 23}}}))
    Image.new("RGB", (1, 1)).save(preview, pnginfo=meta)
    adapter = ComfyOpt()
    result = asyncio.run(adapter.prepare(ctx, preview, basis))
    assert not list((tmp_path / "capture").glob("*.png"))
    assert result.artifact
    reference = next(c.path for c in result.companions if c.role == "reference_image")
    assert reference == preview
    with Image.open(reference) as image:
        prompt = json.loads(image.info["prompt"])
    assert prompt["3"]["inputs"]["seed"] == 23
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
    ctx = project(tmp_path, tmp_path / "capture")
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


@pytest.fixture(autouse=True)
def offline_catalog(monkeypatch: pytest.MonkeyPatch) -> None:

    async def reply(
        client: httpx.AsyncClient, req: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        assert req.url.path == "/object_info"
        load = {
            "input": {"required": {"image": [["x.png"], {"image_upload": True}]}},
            "output": ["IMAGE", "MASK"],
            "output_name": ["IMAGE", "MASK"],
        }
        catalog = {
            "LoadImage": load,
            "RemoteImage": {"api_node": True, "input": {"required": {}}, "output": []},
            "LocalNode": {"api_node": False, "input": {"required": {}}, "output": []},
        }
        return httpx.Response(200, json=catalog, request=req)

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)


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
    ctx = project(tmp_path, dest)
    ctx.inputs = dict(inputs)
    return asyncio.run(ComfyOpt().editable_copy(ctx, artifact, [], controls))


def test_editable_copy_and_publication_reuse_annotated_output(tmp_path: Path) -> None:
    folders = {"front": tmp_path / "output/old", "side": tmp_path / "input"}
    for folder in folders.values():
        folder.mkdir(parents=True)
        Image.new("RGB", (4, 4), "red").save(folder / "photo.png")
    inputs = {label: folder / "photo.png" for label, folder in folders.items()}
    dest = tmp_path / "Trellis" / "copy.json"
    limitations = _copy(tmp_path, inputs, dest)
    assert any("/1/inputs/image" in issue for issue in limitations)

    nodes = {n["id"]: n for n in json.loads(dest.read_text())["nodes"]}
    names = [nodes[1]["widgets_values"][0], nodes[2]["widgets_values"][0]]
    assert names == ["old/photo.png [output]", "photo.png"]
    assert set(tmp_path.rglob("*.png")) == set(inputs.values())
    staged = {
        k: {"class_type": "LoadImage", "inputs": {"image": n}}
        for k, n in zip("12", names, strict=True)
    }
    source = tmp_path / "output/preview.png"
    meta = PngInfo()
    meta.add_text("prompt", json.dumps(staged))
    Image.new("RGB", (4, 4)).save(source, pnginfo=meta)
    ctx = project(tmp_path, tmp_path / "c")
    result = asyncio.run(ComfyOpt().prepare(ctx, source, None))
    assert not result.unresolved
    assert result.inputs == {"1": inputs["front"], "2": inputs["side"]}
    assert any(c.shared and c.path == source for c in result.companions)

    # Reusing one parent binding for both would silently overwrite the first photo.
    basis = Basis(tmp_path / "workflow.json", {"images": {"1": "front", "2": "front"}})
    conflict = asyncio.run(ComfyOpt().prepare(ctx, source, basis))
    assert conflict.artifact is None
    assert any("front" in item["message"] for item in conflict.unresolved)


def test_editable_copy_reports_missing_or_refused_photos_without_writing(tmp_path: Path) -> None:
    project(tmp_path)
    present = tmp_path / "input/photo.png"
    present.write_bytes(b"x")
    dest = tmp_path / "Trellis" / "copy.json"
    with pytest.raises(ValueError, match="side.*gone.png.*Missing"):
        _copy(tmp_path, {"front": present, "side": tmp_path / "input/gone.png"}, dest)
    with pytest.raises(ValueError, match="side"):
        _copy(tmp_path, {"front": present}, dest)
    with pytest.raises(ValueError, match="Import"):
        _copy(tmp_path, {"front": present, "side": tmp_path / "outside.png"}, dest)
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
            {"id": 4, "type": "KSampler", "widgets_values_named": {"seed": 2**63 + 1}},
        ],
        "links": [],
    }
    source.write_text(json.dumps(layout))

    async def strip(ui: Object, url: str, warnings: list[str]) -> Object:
        nodes = json.loads(json.dumps(ui), parse_int=lambda s: int(float(s)))["nodes"]
        return {
            str(n["id"]): {
                "class_type": n["type"],
                "inputs": n["widgets_values"]
                if isinstance(n["widgets_values"], dict)
                else {"seed" if n["type"] == "KSampler" else "text": n["widgets_values"][0]},
            }
            for n in nodes
        }

    monkeypatch.setattr("comfy_opt.prepare.convert", strip)
    capture = tmp_path / "review"
    ctx = project(tmp_path, capture)
    result = asyncio.run(ComfyOpt().prepare(ctx, source))
    assert result.artifact
    graph = json.loads(result.artifact.read_text())
    assert graph["1"]["inputs"]["seed"] == seed
    assert graph["2"]["inputs"]["seed"] == 2**64 - 1
    assert graph["3"]["inputs"]["text"] == str(seed)
    assert graph["4"]["inputs"]["seed"] == 2**63 + 1
    assert [r["start"] for r in result.controls["randomness"]] == [seed, 2**64 - 1, 2**63 + 1]
    assert json.loads((capture / "layout.json").read_text()) == layout


def test_review_reports_malformed_canvas_node(tmp_path: Path) -> None:
    path = tmp_path / "canvas.json"
    path.write_text('{"nodes": [null], "links": []}')
    result = asyncio.run(ComfyOpt().prepare(project(tmp_path, tmp_path / "capture"), path))
    assert result.artifact is None
    assert "nodes[0]" in result.unresolved[0]["message"]


def test_review_warns_once_about_installed_api_nodes(tmp_path: Path) -> None:
    path = tmp_path / "graph.json"
    kinds = ["RemoteImage", "RemoteImage", "LocalNode", "NotInstalled"]
    graph = {str(i): {"class_type": kind, "inputs": {}} for i, kind in enumerate(kinds)}
    path.write_text(json.dumps(graph))
    result = asyncio.run(ComfyOpt().prepare(project(tmp_path, tmp_path / "capture"), path, None))
    assert result.artifact
    external = [w for w in result.warnings if "external service" in w]
    assert len(external) == 1
    assert external[0].count("RemoteImage") == 1
    assert "LocalNode" not in external[0] and "NotInstalled" not in external[0]


def test_loader_boundary_rejects_ambiguous_paths_and_escaping_links(tmp_path: Path) -> None:
    from comfy_opt.shared import SharedMedia

    ctx = project(tmp_path)
    media = SharedMedia(tmp_path, ctx.settings)
    original = tmp_path / "input/photo.png"
    original.write_bytes(b"sample")
    (tmp_path / "output/link.png").symlink_to(original)
    assert media.resolve("photo.png [input]") == original
    assert media.bindings(
        {"1": {"class_type": "LoadImageMask", "inputs": {"image": "photo.png [input]"}}},
        {"1": "pair"},
        {"pair": [original, tmp_path / "external.png"]},
    ) == {"1": "photo.png [input]"}
    for value in (
        "link.png [output]",
        "photo.png [temp]",
        "../input/photo.png",
        str(original),
        "photo.pngX[input]",
    ):
        with pytest.raises(ValueError):
            media.resolve(value)
    with pytest.raises(ValueError):
        SharedMedia(tmp_path, ctx.settings | {"input_dir": str(tmp_path.parent)})


@pytest.mark.parametrize("missing", ["1", "2"])
def test_shared_binding_cannot_approve_a_substitute_for_a_missing_photo(
    tmp_path: Path, missing: str
) -> None:
    ctx = project(tmp_path, tmp_path / "capture")
    Image.new("RGB", (1, 1)).save(tmp_path / "input/valid.png")
    graph: Object = {
        n: {"class_type": "LoadImage", "inputs": {"image": "valid.png"}} for n in ("1", "2")
    }
    source = tmp_path / "graph.json"
    source.write_text(json.dumps(graph))
    basis = Basis(source, {"images": {"1": "front", "2": "front"}})
    adapter = ComfyOpt()
    valid = asyncio.run(adapter.prepare(ctx, source, basis))
    assert valid.artifact and valid.inputs == {"front": tmp_path / "input/valid.png"}

    graph[missing]["inputs"]["image"] = "missing.png"
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(graph))
    rejected = asyncio.run(adapter.prepare(project(tmp_path, tmp_path / "failed"), edited, basis))
    assert rejected.artifact is None and "front" not in rejected.inputs
    assert any(
        "front" in item["message"] and "missing.png" in item["message"]
        for item in rejected.unresolved
    )


@pytest.mark.parametrize("sibling", [True, False])
def test_directory_capture_cannot_follow_workflow_out_of_the_selected_folder(
    tmp_path: Path, sibling: bool
) -> None:
    root = tmp_path / "project"
    folder = root / "saved"
    folder.mkdir(parents=True)
    external = (root if sibling else tmp_path) / "outside.json"
    external.write_text(json.dumps({"1": {"class_type": "EmptyImage", "inputs": {}}}))
    workflow = folder / "workflow.json"
    workflow.symlink_to(external)
    adapter = ComfyOpt()
    denied = asyncio.run(adapter.prepare(project(root, root / "failed"), folder))
    assert denied.artifact is None and denied.unresolved[0]["field"] == "source.path"
    workflow.unlink()
    workflow.write_bytes(external.read_bytes())
    assert asyncio.run(adapter.prepare(project(root, root / "accepted"), folder)).artifact


def _copy_graph(tmp_path: Path, graph: dict[str, Object]) -> Path:
    artifact = tmp_path / "workflow.json"
    artifact.write_text(json.dumps(graph))
    dest = tmp_path / "Trellis" / "copy.json"
    asyncio.run(ComfyOpt().editable_copy(project(tmp_path, dest), artifact, [], {"randomness": []}))
    return dest


def _loader(**inputs: object) -> Object:
    return {"class_type": "LoadImage", "inputs": {"image": "x.png", **inputs}}


@pytest.mark.parametrize("ids", [["01", "1"], ["7", "loader"], ["9007199254740993"]])
def test_editable_copy_refuses_ids_it_cannot_keep_before_writing(
    tmp_path: Path, ids: list[str]
) -> None:
    with pytest.raises(ValueError, match="Node ID"):
        _copy_graph(tmp_path, {i: _loader() for i in ids})
    assert not (tmp_path / "Trellis").exists()


def test_editable_copy_keeps_canonical_ids(tmp_path: Path) -> None:
    dest = _copy_graph(tmp_path, {"12": _loader(), "5": _loader()})
    saved = json.loads(dest.read_text())
    assert [n["id"] for n in saved["nodes"]] == [12, 5]
    assert saved["last_node_id"] == 12


@pytest.mark.parametrize(
    ("link", "message"),
    [(["9", 0], "missing node 9"), (["2", 5], "output 5.*has 2")],
)
def test_editable_copy_refuses_links_to_missing_nodes_or_outputs(
    tmp_path: Path, link: list[object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _copy_graph(tmp_path, {"1": _loader(image=link), "2": _loader()})
    assert not (tmp_path / "Trellis").exists()
