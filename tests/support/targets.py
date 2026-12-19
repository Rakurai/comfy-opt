"""Helpers for tests that inspect an imported experiment target."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import yaml
from typer.testing import Result

from tests.support.ui import FIXTURES


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


GOAL = """\
task_type: text_to_image
axes:
  - name: placeholder_axis
    description: What a good image looks like on this axis.
    weight: 1
"""


def starting_files(repo: Path, name: str) -> None:
    """The files a started project holds beside its workflow: manifest, policy, goal and the
    ignore rule for run output."""
    clo = repo / "clo"
    clo.mkdir(exist_ok=True)
    manifest = {
        "id": name,
        "name": name,
        "platform": "comfy-opt",
        "secrets": {
            "optional": ["COMFYUI_URL"],
            "scaffold": ["COMFYUI_URL"],
            "standalone_run_id": "COMFY_OPT_RUN_ID",
        },
        "surface": [
            {
                "id": "workflow",
                "kind": "workflow",
                "path": "workflow.json",
                "directory": False,
                "description": "API-format workflow",
            }
        ],
    }
    policy = {
        "objective": {"primary_metric": "weighted_blend", "direction": "maximize"},
        "platform_policy": {"tuning": {"frozen": []}},
    }
    (clo / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (clo / "policy.yaml").write_text(yaml.safe_dump(policy, sort_keys=False))
    (repo / "goal.yaml").write_text(GOAL)
    (repo / ".gitignore").write_text("output/\n")


def t2i_project(tmp_path: Path) -> Path:
    """A committed project at `tmp_path/experiment` holding the text-to-image fixture as its
    `workflow.json`: node 3 is the sampler, node 6 the positive prompt, node 9 the only
    `SaveImage`."""
    target = tmp_path / "experiment"
    target.mkdir()
    git(target, "init", "--quiet")
    (target / "workflow.json").write_bytes((FIXTURES / "t2i_api_expected.json").read_bytes())
    starting_files(target, target.name)
    commit_all(target)
    return target


def load_yaml(path: Path) -> dict[str, Any]:
    document = yaml.safe_load(path.read_text())
    assert isinstance(document, dict)
    return document


def is_connection(value: object) -> bool:
    """A node reference and slot index, as the API format writes a connection."""
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], str)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def stderr_error(result: Result) -> dict[str, Any]:
    """The structured error of a failed command, after checking the contract's shape."""
    assert result.exit_code != 0
    assert result.stdout == ""
    error: dict[str, Any] = json.loads(result.stderr)
    assert set(error) == {"code", "message", "details"}
    assert isinstance(error["message"], str) and error["message"]
    return error


def commit_all(repo: Path) -> None:
    git(repo, "add", "-A")
    git(
        repo,
        "-c", "user.name=test", "-c", "user.email=test@localhost", "-c", "commit.gpgsign=false",
        "commit", "--quiet", "--no-verify", "-m", "Baseline",
    )
