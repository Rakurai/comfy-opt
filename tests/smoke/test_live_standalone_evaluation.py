"""Live standalone evaluation through optimus's `clo evaluate`. Run only on the engineer's
authorization.

Covers walking-skeleton slice 3 (R1 to R7) against a real ComfyUI: one imported target is
evaluated once with no analyst endpoint, so its outputs are measured and not judged, its status
file and results manifest are read back, a reused run id is refused, a graph ComfyUI rejects
ends `failed` with phase `submit`, and an unreachable ComfyUI fails before submission. Needs a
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
from clo.cli.app import app as clo_app
from typer.testing import CliRunner

from comfy_opt.cli import app as comfy_opt_app
from tests.smoke.live import comfyui_url, smoke_workflow, write_report

pytestmark = pytest.mark.smoke

UNREACHABLE_URL = "http://127.0.0.1:9"
FIXED_SEED = 42
MODEL_FILE_INPUTS = ("ckpt_name", "lora_name", "vae_name", "unet_name")


def evaluate(target: Path, run_id: str, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", run_id)
    return CliRunner().invoke(clo_app, ["evaluate", "-d", str(target), "-o", "json"])


def run_dir(target: Path, run_id: str) -> Path:
    return target / "output" / "evaluations" / run_id


def read(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text())
    return document


def set_manifest_url(target: Path, url: str) -> None:
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {"comfyui_url": url}
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def test_live_standalone_evaluation_of_an_imported_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_URL", comfyui_url())
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(smoke_workflow()))
    target = tmp_path / "experiment"
    imported = CliRunner().invoke(comfy_opt_app, ["import", str(source), str(target)])
    assert imported.exit_code == 0, imported.stderr
    report: dict[str, Any] = {}

    template = json.loads((target / "template.json").read_text())
    seeded = [i for i, n in template.items() if isinstance(n["inputs"].get("seed"), int)]
    assert seeded, "the smoke workflow needs a node with an integer seed input"
    for node_id in seeded:
        template[node_id]["inputs"]["seed"] = FIXED_SEED
    (target / "template.json").write_text(json.dumps(template, indent=2) + "\n")
    for path in (target / "surfaces").glob("*.yaml"):
        document = yaml.safe_load(path.read_text())
        for node_id in seeded:
            if node_id in document and "seed" in document[node_id]:
                document[node_id]["seed"] = FIXED_SEED
        path.write_text(yaml.safe_dump(document, sort_keys=False))

    first = f"smoke-{uuid.uuid4().hex[:8]}"
    done = evaluate(target, first, monkeypatch)
    assert done.exit_code == 0, done.output
    evaluation = json.loads(done.stdout)
    status = read(run_dir(target, first) / "status.json")
    manifest = read(run_dir(target, first) / "manifest.json")
    report["evaluation"] = evaluation
    report["status"] = status
    report["manifest"] = manifest
    assert status["state"] == "complete"
    assert manifest["layout_version"] == 1 and manifest["state"] == "complete"
    outputs = [o for r in manifest["replicas"] for o in r["outputs"]]
    assert outputs
    for output in outputs:
        retained = run_dir(target, first) / output["file"]
        assert retained.is_file() and output["decoded"] is True
        assert output["status"] == "evaluator_failed_with_image"
        assert output["metrics"] is not None
        assert output["missing_evidence"] == [{"kind": "analyst_not_configured", "target": None}]
    assert manifest["analyst_skipped"] == {"reason": "analyst_not_configured", "variable": None}
    assert evaluation["details"]["run_id"] == first
    assert evaluation["aggregate_metrics"] == {}
    assert evaluation["judgment"] == "unjudged"

    report["seeds"] = manifest["replicas"][0]["seeds"]
    assert FIXED_SEED in report["seeds"].values()

    again = evaluate(target, first, monkeypatch)
    assert again.exit_code == 1
    assert json.loads(again.stderr)["code"] == "PLATFORM_FAILED"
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
    broken[node_id]["inputs"][key] = "comfy-opt-smoke-no-such-model.safetensors"
    (target / "template.json").write_text(json.dumps(broken, indent=2) + "\n")
    for path in (target / "surfaces").glob("*.yaml"):
        document = yaml.safe_load(path.read_text())
        if node_id in document and key in document[node_id]:
            document[node_id][key] = "comfy-opt-smoke-no-such-model.safetensors"
            path.write_text(yaml.safe_dump(document, sort_keys=False))
    rejected = f"smoke-{uuid.uuid4().hex[:8]}"
    result = evaluate(target, rejected, monkeypatch)
    assert result.exit_code == 1, result.output
    assert json.loads(result.stderr)["code"] == "RUN_FAILED"
    report["rejected"] = {"status": read(run_dir(target, rejected) / "status.json")}
    assert report["rejected"]["status"]["state"] == "failed"
    assert report["rejected"]["status"]["failure"]["phase"] == "submit"

    set_manifest_url(target, UNREACHABLE_URL)
    down = f"smoke-{uuid.uuid4().hex[:8]}"
    result = evaluate(target, down, monkeypatch)
    assert result.exit_code == 1
    error = json.loads(result.stderr)
    assert error["code"] == "PLATFORM_FAILED" and "unreachable" in error["message"].lower()
    status = read(run_dir(target, down) / "status.json")
    report["unreachable"] = status
    assert status["state"] == "failed" and status["failure"]["phase"] == "unreachable"

    write_report("standalone_evaluation.json", report)
