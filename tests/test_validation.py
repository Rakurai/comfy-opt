"""Link types follow dynamic match types, failed patches name the node's class, and a
prepared split-loader starter survives an ordinary prompt and size edit."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from loam.adapter import Context

from comfy_opt import validate as validation
from comfy_opt.adapter import ComfyOpt
from comfy_opt.validate import links

from .test_controls import STEPS, apply

MATCH = "COMFY_MATCHTYPE_V3"


def _match(template: str, allowed: str = "IMAGE,MASK") -> list[Any]:
    return [MATCH, {"template": {"template_id": template, "allowed_types": allowed}}]


INFO: dict[str, Any] = {
    "Load": {"output": ["IMAGE", "MASK"], "input": {"required": {}}},
    "Model": {"output": ["MODEL"], "input": {"required": {}}},
    "Blur": {
        "output": [MATCH],
        "output_matchtypes": ["t"],
        "input": {"required": {"image": _match("t"), "sigma": ["FLOAT", {"max": 10}]}},
    },
    "Blend": {
        "output": [MATCH],
        "output_matchtypes": ["t"],
        "input": {"required": {"a": _match("t"), "b": _match("t")}},
    },
    "Switch": {
        "output": [MATCH],
        "output_matchtypes": ["t"],
        "input": {"required": {"on_false": _match("t", "*"), "on_true": _match("t", "*")}},
    },
    "Save": {"output": [], "input": {"required": {"images": ["IMAGE"]}}},
    "Grow": {"output": ["MASK"], "input": {"required": {"mask": ["MASK"]}}},
}


def _check(graph: dict[str, Any]) -> list[str]:
    for node in graph.values():
        node.setdefault("inputs", {})
    diagnostics, cycles = links(graph, INFO)
    assert not cycles
    return [d.message for d in diagnostics]


def _node(kind: str, **inputs: Any) -> dict[str, Any]:
    return {"class_type": kind, "inputs": inputs}


def test_match_type_outputs_follow_the_connected_input() -> None:
    image = {"1": _node("Load"), "2": _node("Blur", image=["1", 0], sigma=2)}
    assert _check({**image, "3": _node("Save", images=["2", 0])}) == []
    mask = {"1": _node("Load"), "2": _node("Blur", image=["1", 1], sigma=2)}
    assert _check({**mask, "3": _node("Grow", mask=["2", 0])}) == []
    # The blurred mask is still a mask, so an image consumer is a real mismatch.
    (problem,) = _check({**mask, "3": _node("Save", images=["2", 0])})
    assert "Node 3" in problem and "images" in problem and "IMAGE" in problem and "MASK" in problem
    chain = {**mask, "3": _node("Blur", image=["2", 0]), "4": _node("Save", images=["3", 0])}
    assert len(_check(chain)) == 1


def test_match_type_inputs_accept_only_their_allowed_types() -> None:
    assert _check({"1": _node("Load"), "2": _node("Blur", image=["1", 1])}) == []
    (problem,) = _check({"1": _node("Model"), "2": _node("Blur", image=["1", 0])})
    assert "Node 2" in problem and "IMAGE,MASK" in problem and "MODEL" in problem


def test_shared_template_inputs_must_agree_and_unknown_types_pass() -> None:
    both = {"1": _node("Load"), "2": _node("Blend", a=["1", 0], b=["1", 0])}
    assert _check(both) == []
    assert _check({"1": _node("Load"), "2": _node("Blend", a=["1", 0], b=["1", 1])})
    # Nothing is linked to the template, so the output type is unknown rather than wrong.
    loose = {"1": _node("Blur", sigma=1), "2": _node("Save", images=["1", 0])}
    assert _check(loose) == []
    partial = {**loose, "3": _node("Blend", a=["1", 0]), "4": _node("Grow", mask=["3", 0])}
    assert _check(partial) == []


def test_wildcard_template_inputs_still_agree_and_do_not_cascade() -> None:
    same = {"1": _node("Load"), "2": _node("Switch", on_false=["1", 0], on_true=["1", 0])}
    assert _check({**same, "3": _node("Save", images=["2", 0])}) == []
    mixed = {"1": _node("Load"), "2": _node("Switch", on_false=["1", 0], on_true=["1", 1])}
    # The conflict is reported once at the input, with or without a consumer.
    (problem,) = _check(mixed)
    assert "Node 2 input on_true" in problem and "IMAGE" in problem and "MASK" in problem
    assert len(_check({**mixed, "3": _node("Save", images=["2", 0])})) == 1
    # One linked input leaves the type to the consumer, and an unlinked switch stays unknown.
    half = {"1": _node("Load"), "2": _node("Switch", on_true=["1", 1])}
    assert len(_check({**half, "3": _node("Save", images=["2", 0])})) == 1
    lone = {"2": _node("Switch"), "3": _node("Save", images=["2", 0])}
    assert _check(lone) == []


def test_deep_and_shared_graphs_resolve_without_recursion() -> None:
    graph = {"1": _node("Load")}
    previous = ["1", 0]
    for i in range(2, 2000):
        graph[str(i)] = _node("Switch", on_false=previous, on_true=previous)
        previous = [str(i), 0]
    graph["end"] = _node("Save", images=previous)
    assert _check(graph) == []
    graph["end"] = _node("Grow", mask=previous)
    assert len(_check(graph)) == 1


def test_failed_patch_names_the_class_at_the_failing_edit(tmp_path: Path) -> None:
    edits: list[dict[str, Any]] = [
        {"op": "remove", "path": "/5/inputs/width"},
        {"op": "replace", "path": "/5/class_type", "value": "ModelSamplingSD3"},
        {"op": "replace", "path": "/5/inputs/width", "value": 64},
    ]
    _, problems, _ = apply(tmp_path, edits, {}, None)
    (message,) = problems
    assert "Edit 2" in message and "ModelSamplingSD3" in message
    assert "EmptyLatentImage" in message and "edit 1" in message
    edits = [*STEPS, {"op": "replace", "path": "/3/inputs/x", "value": 1}]
    _, problems, _ = apply(tmp_path, edits, {}, None)
    assert "KSampler" in problems[0] and "edit 1" not in problems[0]


# A prepared starter for a split-loader family: separate diffusion model, text encoder and VAE.
STARTER: dict[str, Any] = {
    "1": _node("UNETLoader", unet_name="family-base.safetensors", weight_dtype="default"),
    "2": _node("CLIPLoader", clip_name="family-encoder.safetensors", type="family"),
    "3": _node("VAELoader", vae_name="family-vae.safetensors"),
    "4": _node("CLIPTextEncode", text="", clip=["2", 0]),
    "5": _node("CLIPTextEncode", text="", clip=["2", 0]),
    "6": _node("EmptyLatent", width=1024, height=1024, batch_size=1),
    "7": _node(
        "KSampler",
        model=["1", 0],
        positive=["4", 0],
        negative=["5", 0],
        latent_image=["6", 0],
        seed=42,
        steps=8,
        cfg=1.0,
    ),
    "8": _node("VAEDecode", samples=["7", 0], vae=["3", 0]),
    "9": _node("SaveImage", images=["8", 0], filename_prefix="starter"),
}
SPLIT: dict[str, Any] = {
    "UNETLoader": {
        "output": ["MODEL"],
        "input": {"required": {"unet_name": [["family-base.safetensors", "other.safetensors"]],
                               "weight_dtype": [["default", "fp8"]]}},
    },
    "CLIPLoader": {
        "output": ["CLIP"],
        "input": {"required": {"clip_name": [["family-encoder.safetensors"]],
                               "type": [["family", "other"]]}},
    },
    "VAELoader": {
        "output": ["VAE"],
        "input": {"required": {"vae_name": [["family-vae.safetensors"]]}},
    },
    "CLIPTextEncode": {
        "output": ["CONDITIONING"],
        "input": {"required": {"text": ["STRING", {"multiline": True}], "clip": ["CLIP"]}},
    },
    "EmptyLatent": {
        "output": ["LATENT"],
        "input": {"required": {"width": ["INT", {"min": 16, "max": 8192}],
                               "height": ["INT", {"min": 16, "max": 8192}],
                               "batch_size": ["INT", {"min": 1, "max": 64}]}},
    },
    "KSampler": {
        "output": ["LATENT"],
        "input": {"required": {"model": ["MODEL"], "positive": ["CONDITIONING"],
                               "negative": ["CONDITIONING"], "latent_image": ["LATENT"],
                               "seed": ["INT", {"min": 0, "max": 2**64 - 1}],
                               "steps": ["INT", {"min": 1, "max": 10000}],
                               "cfg": ["FLOAT", {"min": 0, "max": 100}]}},
    },
    "VAEDecode": {
        "output": ["IMAGE"],
        "input": {"required": {"samples": ["LATENT"], "vae": ["VAE"]}},
    },
    "SaveImage": {
        "output": [],
        "output_node": True,
        "input": {"required": {"images": ["IMAGE"], "filename_prefix": ["STRING", {}]}},
    },
}


def _validate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, graph: dict[str, Any]) -> list[str]:
    async def installed(url: str) -> tuple[dict[str, Any], str]:
        return SPLIT, ""

    monkeypatch.setattr(validation, "object_info", installed)
    candidate = tmp_path / "workflow.json"
    candidate.write_text(json.dumps(graph))
    ctx = Context(
        {},
        [],
        [],
        {},
        None,
        asyncio.Event(),
        project_root=tmp_path,
        source_kind="instruction",
        instruction="Set the prompt and size.",
    )
    controls = {"randomness": [{"path": "/7/inputs/seed", "policy": "fixed", "start": 42}]}
    result = asyncio.run(ComfyOpt().validate(ctx, candidate, None, controls))
    return [d.message for d in result.diagnostics]


def test_prepared_split_loader_starter_takes_a_prompt_and_size_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _validate(tmp_path, monkeypatch, STARTER) == []
    edits: list[dict[str, Any]] = [
        {"op": "replace", "path": "/4/inputs/text", "value": "a glassblower at dusk"},
        {"op": "replace", "path": "/6/inputs/width", "value": 832},
        {"op": "replace", "path": "/6/inputs/height", "value": 1216},
        # Replaceable default: another installed diffusion model in the same family.
        {"op": "replace", "path": "/1/inputs/unet_name", "value": "other.safetensors"},
    ]
    (tmp_path / "edit").mkdir()
    controls = {"randomness": [{"path": "/7/inputs/seed", "policy": "fixed", "start": 42}]}
    candidate = tmp_path / "edit" / "graph.json"
    candidate.write_text(json.dumps(STARTER))
    ctx = Context({}, [], [], {}, None, asyncio.Event(), project_root=tmp_path, source_kind="edits")
    kept, problems = asyncio.run(ComfyOpt().apply_edits(ctx, candidate, edits, controls))
    assert problems == [] and kept == controls
    edited = json.loads(candidate.read_text())
    assert edited["6"]["inputs"]["height"] == 1216 and edited["7"]["inputs"]["seed"] == 42
    assert _validate(tmp_path, monkeypatch, edited) == []
    # An uninstalled default is reported against its loader, not silently accepted.
    edited["2"]["inputs"]["clip_name"] = "missing.safetensors"
    (problem,) = _validate(tmp_path, monkeypatch, edited)
    assert "Node 2 input clip_name" in problem
