"""A selected preview is independent of both the canvas and the mutable image."""

import asyncio
import json
from pathlib import Path

from loam.adapter import Basis, Context
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from comfy_opt.adapter import ComfyOpt


def test_review_uses_prompt_and_keeps_original_policy(tmp_path: Path) -> None:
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
    adapter = ComfyOpt()
    result = asyncio.run(adapter.prepare(ctx, preview, basis))
    preview.unlink()
    assert result.artifact
    assert json.loads(result.artifact.read_text())["3"]["inputs"]["seed"] == 23
    assert result.controls["randomness"] == [policy | {"start": 23}]
    assert not result.unresolved
    assert any(c.role == "reference_image" and c.path.is_file() for c in result.companions)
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
    assert any(item["field"] == "inputs.3" for item in valid.unresolved)
    assert any("LoadImage node 3" in msg for msg in valid.warnings)
