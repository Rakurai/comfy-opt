"""Live optimization iteration and standalone evaluation. Run only on the engineer's
authorization.

Covers walking-skeleton slice 4 against a real ComfyUI and real models: one `clo optimize`
iteration with a cap of one, then one `clo evaluate`, on one imported target. Needs

- a running ComfyUI at `COMFYUI_URL` (default `http://localhost:8188`);
- `COMFY_OPT_SMOKE_WORKFLOW`, a small UI-format image workflow with one `SaveImage` and its
  checkpoint installed;
- `COMFY_OPT_SMOKE_REPORT_DIR`, where the report is written;
- the frontier endpoint for the planner and proposer: `COMFY_OPT_SMOKE_FRONTIER_URL` (an
  OpenAI-compatible base URL), `COMFY_OPT_SMOKE_FRONTIER_MODEL` (the model name that endpoint
  serves) and `COMFY_OPT_SMOKE_FRONTIER_KEY` (the key itself);
- the local endpoint for the success and failure evaluators, which may read trusted content:
  `COMFY_OPT_SMOKE_LOCAL_URL`, `COMFY_OPT_SMOKE_LOCAL_MODEL` and `COMFY_OPT_SMOKE_LOCAL_KEY`;
- a git identity (`user.name` and `user.email`), because optimus commits.

The test writes the manifest's `platform_config.role_endpoints` itself, naming the two key
variables above, so no key reaches a committed file. Smoke runs have no cost ceiling; the
iteration cap is one. After a run, record the report's findings in the primer
(docs/primer-comfyui-mcp.md), in the open item for the facade under the server's restriction
lists, and tell the lead whether the restriction held on a live server.
"""

from __future__ import annotations

import json
import os
import subprocess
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

REQUIRED = (
    "COMFY_OPT_SMOKE_FRONTIER_URL",
    "COMFY_OPT_SMOKE_FRONTIER_MODEL",
    "COMFY_OPT_SMOKE_FRONTIER_KEY",
    "COMFY_OPT_SMOKE_LOCAL_URL",
    "COMFY_OPT_SMOKE_LOCAL_MODEL",
    "COMFY_OPT_SMOKE_LOCAL_KEY",
)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def configure(target: Path) -> None:
    """Point the manifest at both endpoints by key variable name and cap the chain at one
    iteration, then commit, so the working tree is clean when the chain starts."""
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {
        "comfyui_url": comfyui_url(),
        "role_endpoints": {
            "frontier": {
                "base_url": os.environ["COMFY_OPT_SMOKE_FRONTIER_URL"],
                "model": os.environ["COMFY_OPT_SMOKE_FRONTIER_MODEL"],
                "api_key_env": "COMFY_OPT_SMOKE_FRONTIER_KEY",
            },
            "local": {
                "base_url": os.environ["COMFY_OPT_SMOKE_LOCAL_URL"],
                "model": os.environ["COMFY_OPT_SMOKE_LOCAL_MODEL"],
                "api_key_env": "COMFY_OPT_SMOKE_LOCAL_KEY",
            },
        },
    }
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    policy_path = target / "clo" / "policy.yaml"
    policy = yaml.safe_load(policy_path.read_text())
    policy["stop_conditions"] = {"max_iterations": 1}
    policy_path.write_text(yaml.safe_dump(policy, sort_keys=False))
    git(target, "add", "-A")
    git(target, "commit", "--quiet", "-m", "Configure the smoke chain")


def test_live_optimization_iteration_and_standalone_evaluation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        pytest.fail(f"Set {', '.join(missing)} to the endpoints the roles call")
    monkeypatch.setenv("COMFYUI_URL", comfyui_url())
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(smoke_workflow()))
    target = tmp_path / "experiment"
    imported = CliRunner().invoke(comfy_opt_app, ["import", str(source), str(target)])
    assert imported.exit_code == 0, imported.stderr
    configure(target)
    original_branch = git(target, "rev-parse", "--abbrev-ref", "HEAD")
    chain = f"smoke-{uuid.uuid4().hex[:8]}"
    report: dict[str, Any] = {"chain": chain}

    optimized = CliRunner().invoke(
        clo_app, ["optimize", "-d", str(target), "-o", "json", "--run-id", chain]
    )

    assert optimized.exit_code == 0, optimized.output
    from clo.core.git_ops import experiment_branch_name

    branch = str(experiment_branch_name(chain))
    log = git(target, "log", "--format=%s", branch).splitlines()
    experiments = [s for s in log if s.startswith("clo-exp")]
    assert len(experiments) == 1, log
    message = git(target, "show", "--no-patch", "--format=%B", branch)
    assert "CLO-Primary-Metric: weighted_blend" in message
    tracked = git(target, "ls-tree", "-r", "--name-only", branch).splitlines()
    assert not [path for path in tracked if path.startswith("clo/output")]
    assert not [path for path in tracked if path.endswith((".png", ".jpg", ".txt", ".jsonl"))]
    git(target, "checkout", "--quiet", original_branch)
    assert git(target, "status", "--porcelain", "--untracked-files=all") == ""

    iteration = target / "clo" / "output" / chain / "exp-001"
    assert list((iteration / "outputs").rglob("*.png")), "the output directory holds the media"
    audit = [
        json.loads(line) for line in (iteration / "trust_audit.jsonl").read_text().splitlines()
    ]
    tiers = {record["role"]: record["endpoint_tier"] for record in audit}
    assert tiers["experiment_planner"] == "frontier" and tiers["patch_proposer"] == "frontier"
    assert tiers["success_evaluator"] == "local"
    assert {r["endpoint"] for r in audit if r["endpoint_tier"] == "frontier"} == {
        os.environ["COMFY_OPT_SMOKE_FRONTIER_URL"]
    }
    assert {r["endpoint"] for r in audit if r["endpoint_tier"] == "local"} == {
        os.environ["COMFY_OPT_SMOKE_LOCAL_URL"]
    }
    report["iteration"] = {
        "experiment_commits": len(experiments),
        "audit": audit,
        "status": json.loads((iteration / "status.json").read_text()),
        "has_logs": (iteration / "logs.txt").is_file(),
    }

    run_id = f"smoke-eval-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("COMFY_OPT_RUN_ID", run_id)
    evaluated = CliRunner().invoke(clo_app, ["evaluate", "-d", str(target), "-o", "json"])
    assert evaluated.exit_code == 0, evaluated.output
    run_dir = target / "output" / "evaluations" / run_id
    status = json.loads((run_dir / "status.json").read_text())
    assert status["state"] == "complete"
    report["evaluation"] = {"run_id": run_id, "status": status}

    write_report("optimize.json", report)
