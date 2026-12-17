"""One authorized local vision evaluation using the small apple workflow (#95)."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from comfy_opt import standalone_run
from comfy_opt.cli import app
from tests.smoke.live import comfyui_url, smoke_workflow, write_report
from tests.smoke.test_live_standalone_evaluation import evaluate, read, run_dir
from tests.support.analyst_endpoint import audit_lines
from tests.support.checks import write_goal
from tests.support.goals import axis

pytestmark = pytest.mark.smoke


def configure(target: Path, url: str, model: str) -> None:
    write_goal(
        target,
        axes=[
            axis("adherence", 3, "A red apple on a wooden table"),
            axis("realism", 1, "Natural photographic lighting and detail"),
        ],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )
    path = target / "clo" / "manifest.json"
    manifest = read(path)
    manifest["platform_config"] = {
        "comfyui_url": comfyui_url(),
        "role_endpoints": {
            "local": {"base_url": url, "model": model, "api_key_env": "COMFY_OPT_ANALYST_KEY"},
            "frontier": {
                "base_url": "http://127.0.0.1:9/v1",
                "model": "unused",
                "api_key_env": "UNUSED_FRONTIER_KEY",
            },
        },
    }
    path.write_text(json.dumps(manifest))


def check_evidence(directory: Path, outputs: list[dict[str, Any]], public: str) -> None:
    groups = set()
    for output in outputs:
        assert output["decoded"]
        if output["status"] != "scored":
            assert output["status"] == "evaluator_failed_with_image"
            assert any(
                item["kind"] in {"analyst_unavailable", "analyst_malformed"}
                for item in output["missing_evidence"]
            )
            continue
        assert set(output["scores"]) == {"adherence", "realism"}
        assert all(0 <= score <= 1 for score in output["scores"].values())
        assert set(output["detections"]) == {"apple", "text"}
        assert set(output["detections"].values()) <= {"present", "absent", "not_judged"}
        groups.add(output["dedupe_group"])
    files = list((directory / "analysis").glob("*.json"))
    assert {file.name for file in files} == {f"{group}.json" for group in groups}
    for file in files:
        critique = read(file)
        prose = [
            *(item["rationale"] for item in critique["axes"].values()),
            *(item["note"] for item in critique["elements"].values()),
            *critique["issues"],
            *critique["positive_traits"],
            critique["improvement_pressure"],
        ]
        for text in prose:
            if text:
                assert json.dumps(text) not in public


def test_live_analyst(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Count real HTTP requests independently of the audit log."""
    assert os.environ.get("COMFY_OPT_SMOKE_REPORT_DIR")
    url = os.getenv("COMFY_OPT_ANALYST_URL", "http://localhost:1337/v1")
    model = os.getenv("COMFY_OPT_ANALYST_MODEL", "qwen3.8-27b-uncensored")
    if not os.getenv("COMFY_OPT_ANALYST_KEY"):
        monkeypatch.setenv("COMFY_OPT_ANALYST_KEY", "local")
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(smoke_workflow()))
    target = tmp_path / "experiment"
    imported = CliRunner().invoke(app, ["import", str(source), str(target)])
    assert imported.exit_code == 0, imported.stderr
    configure(target, url, model)
    calls: list[float] = []
    open_client = standalone_run.open_analyst_http

    def record_call(request: httpx.Request) -> None:
        assert str(request.url) == f"{url}/chat/completions"
        calls.append(time.monotonic())

    def observed_client(timeout_s: float) -> httpx.Client:
        client = open_client(timeout_s)
        client.event_hooks["request"].append(record_call)
        return client

    monkeypatch.setattr(standalone_run, "open_analyst_http", observed_client)
    run_id = f"analyst-{uuid.uuid4().hex[:8]}"
    directory = run_dir(target, run_id)
    start = time.monotonic()
    done = evaluate(target, run_id, monkeypatch)
    audit = audit_lines(directory)
    manifest = read(directory / "manifest.json") if (directory / "manifest.json").exists() else {}
    outputs = [o for r in manifest.get("replicas", []) for o in r["outputs"]]
    write_report("analyst", {
        "run_id": run_id,
        "elapsed_s": time.monotonic() - start,
        "calls": len(calls),
        "outcomes": [entry["outcome"] for entry in audit],
        "state": manifest.get("state"),
        "model": model,
        "outputs": outputs,
    })
    assert done.exit_code == 0, done.output
    assert read(directory / "status.json")["state"] == manifest["state"] == "complete"
    assert outputs and len(audit) == len(calls) > 0
    for entry in audit:
        assert set(entry) == {"role", "endpoint", "endpoint_tier", "outcome"}
        assert entry["role"] == "visual_analyst"
        assert entry["endpoint_tier"] == "local" and entry["endpoint"] == url
    components = manifest["evaluator"]["components"]
    assert components["analyst"] == "chat-vision"
    assert components["analyst_model"] == model
    assert components["analyst_prompt_version"] == "analyst-1"
    numeric = {key: value for key, value in manifest.items() if key != "prose"}
    check_evidence(directory, outputs, json.dumps([numeric, json.loads(done.stdout)]))
