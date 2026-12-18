"""Live standalone evaluation through optimus's `clo evaluate`. Run only on the engineer's
authorization.

Covers walking-skeleton slice 3 (R1 to R7) against a real ComfyUI: one imported target is
evaluated once with no analyst endpoint, so its outputs are measured and not judged, its status
file and results manifest are read back, a reused run id is refused, a graph ComfyUI rejects
ends `failed` with phase `submit`, and an unreachable ComfyUI fails before submission. Every
reported seed input is pinned to one value through the goal and one replica runs. A refused run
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
import yaml
from typer.testing import CliRunner

from comfy_opt.cli import app as comfy_opt_app
from tests.smoke.live import comfyui_url, smoke_workflow, write_report
from tests.smoke.operator import (
    SEED_VALUE,
    evaluate,
    final_error,
    pin_seeds,
    read_json,
    update_platform_config,
)

pytestmark = pytest.mark.smoke

UNREACHABLE_URL = "http://127.0.0.1:9"
MODEL_FILE_INPUTS = ("ckpt_name", "lora_name", "vae_name", "unet_name")
MISSING_MODEL = "comfy-opt-smoke-no-such-model.safetensors"


def run_dir(target: Path, run_id: str) -> Path:
    return target / "output" / "evaluations" / run_id


def new_run_id() -> str:
    return f"smoke-{uuid.uuid4().hex[:8]}"


def test_live_standalone_evaluation_of_an_imported_target(tmp_path: Path) -> None:
    environment = {"COMFYUI_URL": comfyui_url()}
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(smoke_workflow()))
    target = tmp_path / "experiment"
    imported = CliRunner().invoke(comfy_opt_app, ["import", str(source), str(target)])
    assert imported.exit_code == 0, imported.stderr
    seed_inputs = json.loads(imported.stdout)["seed_inputs"]
    assert seed_inputs, "the smoke workflow needs a node with an integer seed input"
    pin_seeds(target, seed_inputs)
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
    assert report["seeds"] == {f"{e['node_id']}.{e['key']}": SEED_VALUE for e in seed_inputs}

    again = evaluate(target, first, environment)
    assert again.exit_code == 1, again.output
    assert final_error(again.stderr)["code"] == "PLATFORM_FAILED"
    report["reused_id"] = "refused"

    broken = json.loads((target / "template.json").read_text())
    declared = [
        (node_id, key)
        for node_id, node in broken.items()
        for key in MODEL_FILE_INPUTS
        if isinstance(node["inputs"].get(key), str)
    ]
    assert declared, "the smoke workflow declares no model-file input to break"
    node_id, key = declared[0]
    broken[node_id]["inputs"][key] = MISSING_MODEL
    (target / "template.json").write_text(json.dumps(broken, indent=2) + "\n")
    for path in (target / "surfaces").glob("*.yaml"):
        document = yaml.safe_load(path.read_text())
        if node_id in document and key in document[node_id]:
            document[node_id][key] = MISSING_MODEL
            path.write_text(yaml.safe_dump(document, sort_keys=False))
    rejected = new_run_id()
    result = evaluate(target, rejected, environment)
    assert result.exit_code == 1, result.output
    assert final_error(result.stderr)["code"] == "RUN_FAILED"
    report["rejected"] = {"status": read_json(run_dir(target, rejected) / "status.json")}
    assert report["rejected"]["status"]["state"] == "failed"
    assert report["rejected"]["status"]["failure"]["phase"] == "submit"

    update_platform_config(target, comfyui_url=UNREACHABLE_URL)
    down = new_run_id()
    result = evaluate(target, down, environment)
    assert result.exit_code == 1, result.output
    error = final_error(result.stderr)
    assert error["code"] == "PLATFORM_FAILED" and "unreachable" in error["message"].lower()
    status = read_json(run_dir(target, down) / "status.json")
    report["unreachable"] = status
    assert status["state"] == "failed" and status["failure"]["phase"] == "unreachable"

    write_report("standalone_evaluation.json", report)
