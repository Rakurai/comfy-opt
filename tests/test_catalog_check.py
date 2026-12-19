"""What ComfyUI says about a proposal, at the adapter's `check`, and what the guidance lists.

The adapter asks ComfyUI (the offline facade) for its node definitions and its installed models.
An unreachable ComfyUI draws no catalog objection and no model list; the run itself then halts
as a platform failure, as before.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.adapter import make_adapter
from tests.support.checks import add_node, fresh_target, set_input
from tests.support.models import SD15, ModelConnector, installed
from tests.support.offline_comfy import OfflineComfy
from tests.support.proposals import check_context, commit_parent, diff_from_parent, mentions

pytestmark = pytest.mark.usefixtures("isolated_git")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return fresh_target(tmp_path)


def comfy(**by_type: tuple[str, ...]) -> ModelConnector:
    return ModelConnector(OfflineComfy(installed(**by_type)))


def messages(target: Path, connector: ModelConnector | None) -> list[str]:
    found = make_adapter(connector).check(diff_from_parent(target), check_context(target))
    return [objection.message for objection in found]


def break_the_workflow(target: Path) -> None:
    commit_parent(target)
    set_input(target, "4", ckpt_name="missing.safetensors")
    set_input(target, "3", bogus=1)
    add_node(target, "20", "NoSuchNode", {"x": 1})


def test_check_names_uninstalled_models_and_classes(target: Path) -> None:
    break_the_workflow(target)
    names = tuple(f"model{n}.safetensors" for n in range(20))

    found = messages(target, comfy(checkpoints=names))

    assert len(found) == 3
    [model] = mentions(found, "Node 4", "ckpt_name", "missing.safetensors")
    assert "model11.safetensors" in model and "model12.safetensors" not in model
    [unknown_input] = mentions(found, "Node 3", "bogus")
    assert "seed" in unknown_input and "steps" in unknown_input
    assert mentions(found, "Node 20", "NoSuchNode", "not installed")


def test_check_skips_the_catalog_when_comfyui_is_unreachable(target: Path) -> None:
    break_the_workflow(target)

    assert messages(target, None) == []


def test_check_passes_a_workflow_ComfyUI_knows(target: Path) -> None:
    commit_parent(target)
    set_input(target, "6", text="a lighthouse")

    assert messages(target, comfy(checkpoints=(SD15,))) == []


def fragment(connector: ModelConnector | None) -> str:
    return str(make_adapter(connector).prompt_fragment())


def test_the_guidance_lists_installed_models_by_loader_input() -> None:
    names = tuple(f"model{n}.safetensors" for n in range(60))

    text = fragment(comfy(checkpoints=names, loras=("style.safetensors",)))

    assert "workflow.json" in text
    [line] = [ln for ln in text.splitlines() if ln.startswith("CheckpointLoaderSimple")]
    assert line.split(": ", 1)[1].split(", ") == list(names[:40])
    assert "LoraLoader.lora_name: style.safetensors" in text
    assert "VAELoader" not in text


def test_the_guidance_leaves_the_list_out_when_comfyui_is_unreachable() -> None:
    text = fragment(None)

    assert "workflow.json" in text
    assert "ckpt_name:" not in text


def test_the_guidance_names_the_seed_rule_and_no_surface_files() -> None:
    text = fragment(None)

    assert "To give a different image, change the seed" in text
    assert "never change a seed to improve a score" in text
    assert "surfaces" not in text and "template.json" not in text
