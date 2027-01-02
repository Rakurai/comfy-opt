"""The workflow editor lists only safe literals and locks a sample to what was submitted."""

import asyncio
import copy
from typing import Any

import pytest
from loam.adapter import WorkflowEditor

from comfy_opt import editor
from comfy_opt.adapter import ComfyOpt

BIG = 2**63 + 1
LIMIT = 2**64 - 1

DEFINITIONS: dict[str, Any] = {
    "KSampler": {
        "input": {
            "required": {
                "seed": ["INT", {"min": 0, "max": LIMIT, "control_after_generate": 1}],
                "steps": ["INT", {"default": 20, "min": 1, "max": 10000}],
                "cfg": ["FLOAT", {"default": 8.0, "min": 0.0, "max": 100.0}],
                "sampler_name": [["euler", "ddim"]],
                "model": ["MODEL"],
            }
        }
    },
    "CLIPTextEncode": {
        "input": {"required": {"text": ["STRING", {"multiline": True}], "clip": ["CLIP"]}}
    },
    "Toggle": {
        "input": {
            "required": {
                "enabled": ["BOOLEAN", {}],
                "mode": ["COMBO", {"options": ["fast", "slow"]}],
                "levels": ["COMBO", {"options": [1, 2]}],
                "wired": ["INT", {"forceInput": True}],
            }
        }
    },
    "LoadImage": {"input": {"required": {"image": [["a.png", "b.png"], {}]}}},
    "SaveImage": {"input": {"required": {"filename_prefix": ["STRING", {}], "images": ["IMAGE"]}}},
    "PrimitiveInt": {"input": {"required": {"value": ["INT", {}]}}},
}

GRAPH: dict[str, Any] = {
    "1": {
        "class_type": "KSampler",
        "inputs": {
            "seed": 7,
            "steps": BIG,
            "cfg": 7.5,
            "sampler_name": "euler",
            "model": ["9", 0],
        },
    },
    "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "a cat", "clip": ["9", 1]}},
    "3": {
        "class_type": "Toggle",
        "inputs": {"enabled": False, "mode": "slow", "levels": 1, "wired": ["4", 0]},
    },
    "4": {"class_type": "PrimitiveInt", "inputs": {"value": 3}},
    "5": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
    "6": {"class_type": "SaveImage", "inputs": {"filename_prefix": "ComfyUI", "images": ["1", 0]}},
    "7": {"class_type": "Unknown", "inputs": {"size": 3}},
}


def fields(
    monkeypatch: pytest.MonkeyPatch,
    info: dict[str, Any] | None,
    controls: dict[str, Any] | None = None,
    graph: dict[str, Any] = GRAPH,
) -> tuple[list[dict[str, Any]], str | None]:
    async def lookup(url: str) -> tuple[dict[str, Any] | None, str]:
        assert url == "http://project.test:1"
        return info, "" if info else "ConnectError: unavailable"

    monkeypatch.setattr(editor, "object_info", lookup)
    settings = {"comfyui_url": "http://project.test:1"}
    return asyncio.run(ComfyOpt.scalar_fields(settings, graph, controls or {}))


def test_only_reliable_literal_fields_are_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A listed field can be edited exactly. Links, seeds, bindings and routing never appear."""
    controls = {"frozen": ["/1/inputs/cfg"], "images": {"5": "photo"}}
    found, why = fields(monkeypatch, DEFINITIONS, controls)
    assert why is None
    by_path = {f["path"]: f for f in found}
    assert set(by_path) == {
        "/1/inputs/steps",
        "/1/inputs/sampler_name",
        "/2/inputs/text",
        "/3/inputs/enabled",
        "/3/inputs/mode",
        "/4/inputs/value",
    }
    assert by_path["/1/inputs/steps"] == dict(
        node="1",
        class_type="KSampler",
        field="steps",
        path="/1/inputs/steps",
        value=BIG,
        type="integer",
        min=1,
        max=10000,
        choices=[],
    )
    assert by_path["/1/inputs/sampler_name"]["choices"] == ["euler", "ddim"]
    assert by_path["/3/inputs/mode"]["choices"] == ["fast", "slow"]
    assert by_path["/3/inputs/mode"]["type"] == "text"
    assert by_path["/3/inputs/enabled"]["type"] == "boolean"
    assert by_path["/3/inputs/enabled"]["value"] is False
    assert by_path["/2/inputs/text"]["min"] is None


def test_float_and_shared_seed_constant_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    """A float is a number. A constant that feeds a seed is randomness, not an editable field."""
    graph = copy.deepcopy(GRAPH)
    graph["1"]["inputs"]["seed"] = ["4", 0]
    found, _ = fields(monkeypatch, DEFINITIONS, {"frozen": ["/2/inputs"]}, graph)
    by_path = {f["path"]: f for f in found}
    assert by_path["/1/inputs/cfg"]["type"] == "number"
    assert by_path["/1/inputs/cfg"]["value"] == 7.5
    assert "/4/inputs/value" not in by_path
    assert "/2/inputs/text" not in by_path


def test_unavailable_definitions_give_actionable_empty_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without definitions nothing is guessed, and the reason leaks no local detail."""
    found, why = fields(monkeypatch, None)
    assert found == []
    assert why and "JSON Patch" in why and "ConnectError" not in why


def test_adapter_offers_the_editor_protocol() -> None:
    assert isinstance(ComfyOpt(), WorkflowEditor)


# --- lock_controls ------------------------------------------------------------

LOCK_GRAPH: dict[str, Any] = {
    "1": {"class_type": "KSampler", "inputs": {"seed": BIG, "steps": 20}},
    "2": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 11}},
    "3": {"class_type": "RandomNoise", "inputs": {"noise_seed": LIMIT}},
    "4": {"class_type": "LoadImage", "inputs": {"image": "comfy-opt-4-abc.png"}},
}
LOCK_CONTROLS: dict[str, Any] = {
    "randomness": [
        {"path": "/1/inputs/seed", "policy": "increment", "start": BIG - 2},
        {"path": "/2/inputs/noise_seed", "policy": "random", "start": 1},
    ],
    "frozen": ["/3/inputs/noise_seed", "/1/inputs/steps"],
    "images": {"4": "photo"},
}
SUBMITTED: dict[str, Any] = {
    "draw": 3,
    "overrides": [
        {"path": "/1/inputs/seed", "policy": "increment", "value": BIG},
        {"path": "/2/inputs/noise_seed", "policy": "random", "value": 11},
    ],
    "uploads": {"4": "comfy-opt-4-abc.png"},
    "prompt_id": "p",
}


def lock(
    controls: dict[str, Any] = LOCK_CONTROLS,
    submitted: dict[str, Any] = SUBMITTED,
    graph: dict[str, Any] = LOCK_GRAPH,
) -> dict[str, Any]:
    return ComfyOpt.lock_controls(graph, controls, submitted)


def test_lock_fixes_varied_and_frozen_sources_at_submitted_values() -> None:
    """Use the submitted integer values even when they exceed browser precision."""
    before = copy.deepcopy(LOCK_CONTROLS)
    locked = lock()
    assert locked == {
        "randomness": [
            {"path": "/1/inputs/seed", "policy": "fixed", "start": BIG},
            {"path": "/2/inputs/noise_seed", "policy": "fixed", "start": 11},
            {"path": "/3/inputs/noise_seed", "policy": "fixed", "start": LIMIT},
        ],
        "frozen": ["/3/inputs/noise_seed", "/1/inputs/steps"],
        "images": {"4": "photo"},
    }
    assert before == LOCK_CONTROLS


def test_lock_checks_earlier_fixed_overrides_under_a_frozen_parent() -> None:
    graph = {"1": LOCK_GRAPH["1"]}
    path = "/1/inputs/seed"
    controls = {
        "randomness": [{"path": path, "policy": "fixed", "start": BIG}],
        "frozen": ["/1/inputs"],
    }
    fixed = {"path": path, "policy": "fixed", "value": BIG}
    assert lock(controls, {"overrides": [fixed]}, graph) == controls
    assert lock(controls, {"overrides": []}, graph) == controls
    for invalid in (fixed | {"value": BIG + 1}, fixed | {"policy": "random"}):
        with pytest.raises(ValueError, match=path):
            lock(controls, {"overrides": [invalid]}, graph)
    with pytest.raises(ValueError, match=path):
        lock(controls | {"frozen": [path]}, {"overrides": [fixed]}, graph)


def test_lock_accepts_fixed_policy_and_frozen_row_without_override() -> None:
    controls = {
        "randomness": [
            {"path": "/1/inputs/seed", "policy": "fixed", "start": BIG},
            {"path": "/3/inputs/noise_seed", "policy": "fixed", "start": LIMIT},
        ],
        "frozen": ["/3/inputs/noise_seed"],
        "images": {},
    }
    submitted = {
        "draw": 1,
        "overrides": [{"path": "/1/inputs/seed", "policy": "fixed", "value": BIG}],
    }
    graph = {k: v for k, v in LOCK_GRAPH.items() if k in ("1", "3")}
    assert [r["path"] for r in lock(controls, submitted, graph)["randomness"]] == [
        "/1/inputs/seed",
        "/3/inputs/noise_seed",
    ]


@pytest.mark.parametrize(
    "replacement",
    [
        {"overrides": []},
        {"overrides": [{"path": []}]},
        {"draw": 2},
        {"uploads": {}},
        {"uploads": {"4": "other.png"}},
        {"overrides": [SUBMITTED["overrides"][0] | {"value": BIG - 1}, SUBMITTED["overrides"][1]]},
        {"overrides": [*SUBMITTED["overrides"], {"path": "/3/inputs/noise_seed", "value": LIMIT}]},
    ],
)
def test_incomplete_or_contradictory_evidence_cannot_lock(replacement: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        lock(submitted=SUBMITTED | replacement)


def test_missing_control_prevents_partial_lock() -> None:
    with pytest.raises(ValueError, match="/3/inputs/noise_seed"):
        lock(LOCK_CONTROLS | {"frozen": ["/1/inputs/steps"]})


def test_lock_never_infers_a_seed_from_a_name() -> None:
    """A field called seed on an unsupported class is not a stochastic source."""
    graph = {"1": {"class_type": "Mystery", "inputs": {"seed": 4}}}
    controls = {"randomness": [{"path": "/1/inputs/seed", "policy": "random", "start": 4}]}
    row = {"path": "/1/inputs/seed", "policy": "random", "value": 4}
    submitted = {"draw": 1, "overrides": [row]}
    with pytest.raises(ValueError, match="not a literal seed"):
        lock(controls, submitted, graph)


def test_inspection_uses_effective_files_and_choices(monkeypatch: pytest.MonkeyPatch) -> None:
    graph = {
        "1": {"class_type": "LoadImage", "inputs": {"image": "example.jpg"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "example.jpg"}},
        "3": {
            "class_type": "Combine",
            "inputs": {"image_style": ["2", 0], "image_composition": ["1", 0]},
        },
        "4": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "vision.pt"}},
        "5": {"class_type": "IPAdapterModelLoader", "inputs": {"ipadapter_file": "plus.bin"}},
    }
    original = copy.deepcopy(graph)

    async def catalog(url: str) -> tuple[dict[str, Any], str]:
        assert url == "http://project.test"
        return {
            "LoadImage": DEFINITIONS["LoadImage"],
            "Combine": {},
            "CLIPVisionLoader": {"input": {"required": {"clip_name": [["vision.pt"]]}}},
            "IPAdapterModelLoader": {
                "input": {"optional": {"ipadapter_file": ["COMBO", {"options": ["other.bin"]}]}}
            },
        }, ""

    monkeypatch.setattr(editor, "object_info", catalog)
    result = asyncio.run(
        ComfyOpt().inspect_workflow(
            {"comfyui_url": "http://project.test"},
            graph,
            {"images": {"1": "pose", "2": "style"}},
            {"pose": "a.png", "style": ["b.png", "c.png"], "unused": "d.png"},
        )
    )
    assert graph == original
    assert "example.jpg" not in result
    lines = result.splitlines()
    assert any("a.png" in line and "image_composition" in line for line in lines)
    assert any("b.png" in line and "c.png" in line and "image_style" in line for line in lines)
    assert "unused" in result and "not bound" in result
    assert any(
        "vision.pt" in line and "listed" in line and "not listed" not in line for line in lines
    )
    assert any("plus.bin" in line and "not listed" in line for line in lines)
    assert "other.bin" not in result


def test_inspection_keeps_unresolved_bindings_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    async def unavailable(url: str) -> tuple[None, str]:
        raise TimeoutError

    monkeypatch.setattr(editor, "object_info", unavailable)
    graph = GRAPH | {"9": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "a.pt"}}}
    result = asyncio.run(
        ComfyOpt().inspect_workflow(
            {"comfyui_url": "http://project.test"}, graph, {"images": {"5": "portrait"}}, {}
        )
    )
    assert "portrait" in result and "not supplied" in result and "no consumers" in result
    assert any("a.pt" in line and "unknown" in line for line in result.splitlines())
    assert "a cat" not in result
