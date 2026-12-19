"""R3: the declared-model-file check, and the scaffold findings that include it.

A project's declared model files are the string values its workflow gives to model-file input
names (a checkpoint, LoRA, VAE or similar). A file is present when ComfyUI lists it under any
model type. A target is sound when the file-only import checks and this check report no error.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tests.support.checks import add_node, fresh_target
from tests.support.models import SD15, installed, sd15_installed


def scaffold(target: Path, models: Any) -> tuple[Any, ...]:
    from comfy_opt.core.scaffold_check import check_scaffold

    return tuple(check_scaffold(target, models))


def test_a_file_listed_under_any_model_type_counts_as_present(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    assert scaffold(target, installed(diffusion_models=(SD15,))) == ()


def test_each_missing_model_file_input_is_reported_with_its_node_and_key(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_node(target, "20", "LoraLoader", {"lora_name": "detail.safetensors", "strength_model": 1.0})
    add_node(target, "21", "VAELoader", {"vae_name": "kl-f8.safetensors"})

    findings = scaffold(target, sd15_installed())

    assert sorted((f.target.node_id, f.target.key) for f in findings) == [
        ("20", "lora_name"),
        ("21", "vae_name"),
    ]
    assert {f.rule for f in findings} == {"model_file_missing"}
