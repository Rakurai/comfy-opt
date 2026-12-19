"""Operator steps shared by the live smoke tests and their offline rehearsal.

Each helper does what an operator does at the command line against a project, and reads
the result as the installed `clo` writes it: the payload on stdout, and on failure a non-zero exit
and, as the last line of stderr, one structured error. Diagnostic lines may precede that line, so
it is the last non-empty line that is parsed, never the whole stream.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from clo.cli.app import app as clo_app
from typer.testing import CliRunner, Result

from comfy_opt.cli import app as comfy_opt_app
from comfy_opt.core.seeds import detect_seed_inputs
from tests.support.checks import set_platform_policy
from tests.support.targets import commit_all, git, starting_files

SEED_VALUE = 42


def final_error(stderr: str) -> dict[str, Any]:
    """The structured error a failed `clo` command ends its stderr with."""
    lines = [line for line in stderr.splitlines() if line.strip()]
    assert lines, "stderr is empty; a failed command must end with a structured error"
    error: dict[str, Any] = json.loads(lines[-1])
    assert {"code", "message"} <= set(error), error
    return error


def build_project(tmp_path: Path, workflow: dict[str, Any]) -> Path:
    """A committed project whose `workflow.json` the converter wrote from the UI-format
    `workflow`, as an operator starts one."""
    source = tmp_path / "workflow-ui.json"
    source.write_text(json.dumps(workflow))
    target = tmp_path / "experiment"
    target.mkdir()
    git(target, "init", "--quiet")
    starting_files(target, target.name)
    converted = CliRunner().invoke(
        comfy_opt_app, ["import", str(source), "--output", str(target / "workflow.json")]
    )
    assert converted.exit_code == 0, converted.stderr
    commit_all(target)
    return target


def scaffold_check(target: Path, env: dict[str, str] | None = None) -> Result:
    return CliRunner().invoke(
        clo_app, ["scaffold-check", "-d", str(target), "-o", "json"], env=env
    )


def scaffold_passes(target: Path) -> dict[str, Any]:
    """Run the check on a sound target: exit 0 and a valid payload with no errors."""
    result = scaffold_check(target)
    assert result.exit_code == 0, result.output
    payload: dict[str, Any] = json.loads(result.stdout)
    assert payload == {"valid": True, "errors": []}
    return payload


def scaffold_fails(target: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    """Run the check on an invalid target: exit 1, the findings on stdout, and `SCAFFOLD_INVALID`
    last on stderr naming the same errors. Returns the stdout payload."""
    result = scaffold_check(target, env)
    assert result.exit_code == 1, result.output
    payload: dict[str, Any] = json.loads(result.stdout)
    assert payload["valid"] is False and payload["errors"], payload
    error = final_error(result.stderr)
    assert error["code"] == "SCAFFOLD_INVALID", error
    assert error["details"] == {"errors": payload["errors"]}
    return payload


def evaluate(target: Path, run_id: str, env: dict[str, str] | None = None) -> Result:
    """`clo evaluate` of `target` under `run_id`; `env` carries `COMFYUI_URL` where it is set."""
    environment = {"COMFY_OPT_RUN_ID": run_id, **(env or {})}
    return CliRunner().invoke(
        clo_app, ["evaluate", "-d", str(target), "-o", "json"], env=environment
    )


def update_platform_config(target: Path, **settings: Any) -> None:
    """Set `settings` in the manifest's `platform_config`, keeping every other setting."""
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {**manifest.get("platform_config", {}), **settings}
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def pin_seeds(target: Path, value: int = SEED_VALUE) -> list[str]:
    """Set every seed input of the workflow to `value` and run one replica; return their names
    as `"<node id>.<key>"`.

    The workflow's seeds are the seeds used, so one stored value renders one image.
    """
    path = target / "workflow.json"
    workflow = json.loads(path.read_text())
    found, _ = detect_seed_inputs(workflow, None)
    assert found, "the workflow has no seed input to set"
    for name in found:
        node_id, key = name.split(".", 1)
        workflow[node_id]["inputs"][key] = value
    path.write_text(json.dumps(workflow, indent=2) + "\n")
    set_platform_policy(target, seed_replicas=1)
    return list(found)


PROOF_STOP_CONDITIONS = {
    "max_iterations": 1,
    "max_abandoned_iterations": 1,
    "repair_attempts_cap": 0,
    "check_retry_cap": 0,
}
"""The `stop_conditions` the bounded SDK proof sets in `clo/policy.yaml`. Zero is a real cap for the
two retry settings, but `max_iterations: 0` means no limit in the installed loop, so it stays 1."""


def bound_run(target: Path) -> None:
    """Set the proof's `stop_conditions` in the policy, keeping every other setting."""
    path = target / "clo" / "policy.yaml"
    policy = yaml.safe_load(path.read_text())
    policy["stop_conditions"] = {**policy.get("stop_conditions", {}), **PROOF_STOP_CONDITIONS}
    path.write_text(yaml.safe_dump(policy, sort_keys=False))


def read_json(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text())
    return document
