"""Live scaffold check on a real imported target. Run only on the engineer's authorization.

Covers R3 (the declared-model-file check against ComfyUI's real model listing, and the sound
target passing optimus's own `clo scaffold-check`) and R4 (the facade's real unreachable
behavior, which the offline fakes can only assume). Needs a running ComfyUI at `COMFYUI_URL`
(default `http://localhost:8188`), `COMFY_OPT_SMOKE_WORKFLOW` naming a small image workflow whose
checkpoint is installed, and `COMFY_OPT_SMOKE_REPORT_DIR` for the report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from clo.cli.app import app as clo_app
from typer.testing import CliRunner

from comfy_opt.cli import app as comfy_opt_app
from tests.smoke.live import smoke_workflow, write_report

pytestmark = pytest.mark.smoke

UNREACHABLE_URL = "http://127.0.0.1:9"
MODEL_FILE_INPUTS = ("ckpt_name", "lora_name", "vae_name", "unet_name")


def scaffold(target: Path) -> dict[str, Any]:
    result = CliRunner().invoke(clo_app, ["scaffold-check", "-d", str(target), "-o", "json"])
    assert result.exception is None, result.output
    payload: dict[str, Any] = json.loads(result.stdout)
    return payload


def point_manifest_at(target: Path, url: str) -> None:
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {"comfyui_url": url}
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def test_live_scaffold_check_on_an_imported_target(tmp_path: Path) -> None:
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(smoke_workflow()))
    target = tmp_path / "experiment"
    imported = CliRunner().invoke(comfy_opt_app, ["import", str(source), str(target)])
    assert imported.exit_code == 0, imported.stderr
    report: dict[str, Any] = {}

    report["sound"] = scaffold(target)
    assert report["sound"] == {"valid": True, "errors": []}

    template = json.loads((target / "template.json").read_text())
    declared = [
        (node_id, key)
        for node_id, node in template.items()
        for key in MODEL_FILE_INPUTS
        if isinstance(node["inputs"].get(key), str)
    ]
    assert declared, "the smoke workflow declares no model-file input to check"
    node_id, key = declared[0]
    template[node_id]["inputs"][key] = "comfy-opt-smoke-no-such-model.safetensors"
    (target / "template.json").write_text(json.dumps(template, indent=2) + "\n")
    report["missing_model"] = scaffold(target)
    assert report["missing_model"]["valid"] is False
    assert any("comfy-opt-smoke-no-such-model" in e for e in report["missing_model"]["errors"])

    point_manifest_at(target, UNREACHABLE_URL)
    report["unreachable"] = scaffold(target)
    assert report["unreachable"]["valid"] is False
    assert any("unreachable" in e.lower() for e in report["unreachable"]["errors"])
    assert len(report["unreachable"]["errors"]) == 1

    write_report("scaffold_check.json", report)
