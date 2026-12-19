"""The scaffold findings: the file-only import checks plus the declared-model-file check."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from comfy_opt.core.checks import Finding, FindingTarget, check_target
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.models import InstalledModels, loader_files
from comfy_opt.core.workflow_file import WORKFLOW_FILE, read_workflow


def check_scaffold(target: Path, models: InstalledModels) -> tuple[Finding, ...]:
    """The file-only findings for `target`, then one error per common loader whose model
    file is not installed.

    Reads files only. A workflow that cannot be read draws no model findings; the file-only
    checks already report it.
    """
    return (*check_target(target), *_check_models(target, models))


def _check_models(target: Path, models: InstalledModels) -> Iterator[Finding]:
    try:
        workflow = read_workflow(target)
    except ComfyOptError:
        return
    for node_id, key, value, _ in loader_files(workflow):
        if not models.has(value):
            yield Finding(
                severity="error",
                rule="model_file_missing",
                message=f"node {node_id} input {key} names {value}, which ComfyUI lacks",
                target=FindingTarget(file=WORKFLOW_FILE, node_id=node_id, key=key),
            )
