"""Live standalone evaluation through optimus's `clo evaluate`. Run only on the engineer's
authorization.

Covers walking-skeleton slice 3 (R1 to R7) against a real ComfyUI: one converted project is
evaluated once with no analyst endpoint, so its outputs are measured and not judged, its status
file and results manifest are read back, a reused run id is refused, a graph ComfyUI rejects
ends `failed` with phase `submit`, and an unreachable ComfyUI fails before submission. Every
seed input of the workflow is set to one value and one replica runs. A refused run
exits 1 and ends stderr with one structured error, after any diagnostic lines. Needs a
running ComfyUI at `COMFYUI_URL` (default `http://localhost:8188`), `COMFY_OPT_SMOKE_WORKFLOW`
naming a small image workflow (one `SaveImage`, checkpoint installed), and
`COMFY_OPT_SMOKE_REPORT_DIR` for the report. Record the report's findings in the primer
(docs/primer-comfyui-mcp.md), in the entries the slice-3 design marked source-read.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from tests.smoke.live import comfyui_url, smoke_workflow, write_report
from tests.smoke.operator import (
    SEED_VALUE,
    build_project,
    evaluate,
    final_error,
    pin_seeds,
    read_json,
)

pytestmark = pytest.mark.smoke

UNREACHABLE_URL = "http://127.0.0.1:9"
MODEL_FILE_INPUTS = ("ckpt_name", "lora_name", "vae_name", "unet_name")
MISSING_MODEL = "comfy-opt-smoke-no-such-model.safetensors"


def run_dir(target: Path, run_id: str) -> Path:
    return target / "clo" / "output" / "evaluations" / run_id


def new_run_id() -> str:
    return f"smoke-{uuid.uuid4().hex[:8]}"


def test_live_standalone_evaluation_of_a_converted_project(tmp_path: Path) -> None:
    environment = {"COMFYUI_URL": comfyui_url()}
    target = build_project(tmp_path, smoke_workflow())
    seed_inputs = pin_seeds(target)
    report: dict[str, Any] = {}

    first = new_run_id()
    done = evaluate(target, first, environment)
    assert done.exit_code == 0, done.output
    evaluation = json.loads(done.stdout)
    status = read_json(run_dir(target, first) / "status.json")
    manifest = read_json(run_dir(target, first) / "manifest.json")
    report["evaluation"] = evaluation
    report["status"] = status
    report["manifest"] = manifest
    assert status["state"] == "complete"
    assert manifest["layout_version"] == 1 and manifest["state"] == "complete"
    [replica] = manifest["replicas"]
    assert replica["outputs"]
    for output in replica["outputs"]:
        retained = run_dir(target, first) / output["file"]
        assert retained.is_file() and output["decoded"] is True
        assert output["status"] == "evaluator_failed_with_image"
        assert output["metrics"] is not None
        assert output["missing_evidence"] == [{"kind": "analyst_not_configured", "target": None}]
    assert manifest["analyst_skipped"] == {"reason": "analyst_not_configured", "variable": None}
    assert evaluation["details"]["run_id"] == first
    assert evaluation["aggregate_metrics"] == {}
    assert evaluation["judgment"] == "unjudged"

    report["seeds"] = replica["seeds"]
    assert report["seeds"] == dict.fromkeys(seed_inputs, SEED_VALUE)

    again = evaluate(target, first, environment)
    assert again.exit_code == 1, again.output
    assert final_error(again.stderr)["code"] == "PLATFORM_FAILED"
    report["reused_id"] = "refused"

    broken = json.loads((target / "workflow.json").read_text())
    declared = [
        (node_id, key)
        for node_id, node in broken.items()
        for key in MODEL_FILE_INPUTS
        if isinstance(node["inputs"].get(key), str)
    ]
    assert declared, "the smoke workflow declares no model-file input to break"
    node_id, key = declared[0]
    broken[node_id]["inputs"][key] = MISSING_MODEL
    (target / "workflow.json").write_text(json.dumps(broken, indent=2) + "\n")
    rejected = new_run_id()
    result = evaluate(target, rejected, environment)
    assert result.exit_code == 1, result.output
    assert final_error(result.stderr)["code"] == "RUN_FAILED"
    report["rejected"] = {"status": read_json(run_dir(target, rejected) / "status.json")}
    assert report["rejected"]["status"]["state"] == "failed"
    assert report["rejected"]["status"]["failure"]["phase"] == "submit"

    down = new_run_id()
    result = evaluate(target, down, {"COMFYUI_URL": UNREACHABLE_URL})
    assert result.exit_code == 1, result.output
    error = final_error(result.stderr)
    assert error["code"] == "PLATFORM_FAILED" and "unreachable" in error["message"].lower()
    status = read_json(run_dir(target, down) / "status.json")
    report["unreachable"] = status
    assert status["state"] == "failed" and status["failure"]["phase"] == "unreachable"

    write_report("standalone_evaluation.json", report)
