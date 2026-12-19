"""R3: the declared-model-file check, and the scaffold findings that include it.

A project's declared model files are the string values its workflow gives to model-file input
names (a checkpoint, LoRA, VAE or similar). A file is present when ComfyUI lists it under any
model type. A target is sound when the file-only import checks and this check report no error.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from comfy_opt.core.checks import check_target
from tests.support.checks import add_node, fresh_target, rules, set_policy, sole, target_of
from tests.support.models import SD15, installed, sd15_installed


def scaffold(target: Path, models: Any) -> tuple[Any, ...]:
    from comfy_opt.core.scaffold_check import check_scaffold

    return tuple(check_scaffold(target, models))


def test_a_sound_target_with_its_checkpoint_installed_has_no_findings(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    assert scaffold(target, sd15_installed()) == ()


def test_a_checkpoint_comfyui_does_not_have_is_a_model_file_missing_error(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    finding = sole(scaffold(target, installed(checkpoints=("other.safetensors",))))

    assert finding.severity == "error"
    assert finding.rule == "model_file_missing"
    assert finding.target == target_of("workflow.json", "4", "ckpt_name")
    assert SD15 in finding.message


def test_an_install_with_no_models_reports_the_declared_checkpoint(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    assert rules(scaffold(target, installed())) == ["model_file_missing"]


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


def test_inputs_that_are_not_model_files_are_never_looked_up(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    workflow = json.loads((target / "workflow.json").read_text())
    named = {
        (node["class_type"], key)
        for node in workflow.values()
        for key, value in node["inputs"].items()
        if isinstance(value, str)
    }
    assert ("KSampler", "sampler_name") in named
    assert ("CLIPTextEncode", "text") in named

    findings = scaffold(target, sd15_installed())

    assert findings == ()


def test_file_only_findings_are_still_reported_beside_the_model_check(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "77", "key": "seed"}])

    findings = scaffold(target, installed())

    assert rules(findings) == ["freeze_node_unknown", "model_file_missing"]
    assert [f for f in findings if f.rule != "model_file_missing"] == list(check_target(target))


def test_the_model_check_reads_files_and_writes_nothing(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    before = {p: p.read_bytes() for p in target.rglob("*") if p.is_file() and ".git" not in p.parts}

    scaffold(target, installed())

    after = {p: p.read_bytes() for p in target.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert after == before
