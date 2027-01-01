"""A disposable project and synthetic native save records."""

import asyncio
from pathlib import Path

import httpx
from loam.adapter import Context, Object


def project(root: Path, *writes: Path) -> Context:
    settings = {"input_dir": "input", "output_dir": "output", "comfyui_url": "http://127.0.0.1:1"}
    for relative in ("input", "output"):
        (root / relative).mkdir(exist_ok=True)
    return Context(settings, [], list(writes), {}, None, asyncio.Event(), project_root=root)


def catalog(req: httpx.Request) -> httpx.Response:
    classes = [
        "KSampler",
        "CheckpointLoaderSimple",
        "SaveImage",
        "LoadImage",
        "ImageScaleBy",
        "EmptyImage",
        "OtherSaver",
    ]
    return httpx.Response(
        200,
        request=req,
        json={kind: {"output_node": kind in ("SaveImage", "OtherSaver")} for kind in classes},
    )


def saved(root: Path, node: str, data: bytes, scope: str = "scope", counter: int = 1) -> Object:
    directory = f"Loam/managed/{scope}"
    folder = root / "output" / directory
    folder.mkdir(exist_ok=True, parents=True)
    name = f"{node}_{counter:05}_.png"
    path = folder / name
    if not path.exists():
        path.write_bytes(data)
    return {"filename": name, "type": "output", "subfolder": directory}
