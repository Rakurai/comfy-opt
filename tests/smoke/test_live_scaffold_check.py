"""Live scaffold check on a real converted project. Run only on the engineer's authorization.

Covers R3 (the declared-model-file check against ComfyUI's real model listing, and the sound
target passing optimus's own `clo scaffold-check`) and R4 (the facade's real unreachable
behavior, which the offline fakes can only assume). An invalid target exits 1 with `valid` false
and the errors on stdout and a final `SCAFFOLD_INVALID` error on stderr. Needs a running ComfyUI
at `COMFYUI_URL` (default `http://localhost:8188`), `COMFY_OPT_SMOKE_WORKFLOW` naming a small image
workflow whose checkpoint is installed, and `COMFY_OPT_SMOKE_REPORT_DIR` for the report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.smoke.live import smoke_workflow, write_report
from tests.smoke.operator import build_project, scaffold_fails, scaffold_passes

pytestmark = pytest.mark.smoke

UNREACHABLE_URL = "http://127.0.0.1:9"
MODEL_FILE_INPUTS = ("ckpt_name", "lora_name", "vae_name", "unet_name")


def test_live_scaffold_check_on_a_converted_project(tmp_path: Path) -> None:
    target = build_project(tmp_path, smoke_workflow())
    report: dict[str, Any] = {}

    report["sound"] = scaffold_passes(target)

    workflow = json.loads((target / "workflow.json").read_text())
    declared = [
        (node_id, key)
        for node_id, node in workflow.items()
        for key in MODEL_FILE_INPUTS
        if isinstance(node["inputs"].get(key), str)
    ]
    assert declared, "the smoke workflow declares no model-file input to check"
    node_id, key = declared[0]
    workflow[node_id]["inputs"][key] = "comfy-opt-smoke-no-such-model.safetensors"
    (target / "workflow.json").write_text(json.dumps(workflow, indent=2) + "\n")
    report["missing_model"] = scaffold_fails(target)
    assert any("comfy-opt-smoke-no-such-model" in e for e in report["missing_model"]["errors"])

    report["unreachable"] = scaffold_fails(target, {"COMFYUI_URL": UNREACHABLE_URL})
    assert any("unreachable" in e.lower() for e in report["unreachable"]["errors"])
    assert len(report["unreachable"]["errors"]) == 1

    write_report("scaffold_check.json", report)
