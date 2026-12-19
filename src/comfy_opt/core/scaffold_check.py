"""The scaffold findings: the file-only import checks plus the declared-model-file check."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from comfy_opt.core.checks import Finding, FindingTarget, check_target
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels
from comfy_opt.core.workflow_file import WORKFLOW_FILE, read_workflow

MODEL_FILE_INPUTS = frozenset(
    {
        "ckpt_name",
        "lora_name",
        "vae_name",
        "unet_name",
        "clip_name",
        "clip_name1",
        "clip_name2",
        "clip_name3",
        "control_net_name",
        "style_model_name",
        "gligen_name",
        "upscale_model_name",
        "model_name",
        "embedding_name",
        "ipadapter_file",
    }
)
"""Input names whose string value names a model file a loader reads."""


def check_scaffold(target: Path, models: InstalledModels) -> tuple[Finding, ...]:
    """The file-only findings for `target`, then one error per declared model file not installed.

    Reads files only. A workflow that cannot be read draws no model findings; the file-only
    checks already report it.
    """
    return (*check_target(target), *_check_models(target, models))


def _check_models(target: Path, models: InstalledModels) -> Iterator[Finding]:
    try:
        workflow = read_workflow(target)
    except ComfyOptError:
        return
    for node_id, node in workflow.items():
        for key, value in node["inputs"].items():
            if key in MODEL_FILE_INPUTS and isinstance(value, str) and not models.has(value):
                yield Finding(
                    severity="error",
                    rule="model_file_missing",
                    message=f"node {node_id} input {key} names {value}, which ComfyUI lacks",
                    target=FindingTarget(file=WORKFLOW_FILE, node_id=node_id, key=key),
                )
