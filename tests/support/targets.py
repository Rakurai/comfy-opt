"""Helpers for tests that inspect an imported experiment target."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import yaml
from click.testing import Result

from comfy_opt.importer import ImportResult, import_workflow
from tests.support.catalogs import t2i_catalog
from tests.support.fakes import FakeCatalogSource
from tests.support.ui import FIXTURES


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def import_t2i(tmp_path: Path) -> tuple[Path, ImportResult]:
    """Import the text-to-image fixture into `tmp_path/experiment`."""
    source = tmp_path / "workflow.json"
    source.write_bytes((FIXTURES / "t2i_ui.json").read_bytes())
    target = tmp_path / "experiment"
    result = import_workflow(source, target, FakeCatalogSource(t2i_catalog()))
    return target, result


def load_yaml(path: Path) -> dict[str, Any]:
    document = yaml.safe_load(path.read_text())
    assert isinstance(document, dict)
    return document


def surface_files(target: Path) -> dict[str, dict[str, Any]]:
    """Every file under `surfaces/`, parsed, keyed by file name."""
    return {path.name: load_yaml(path) for path in sorted((target / "surfaces").glob("*.yaml"))}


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


def handmade_target(tmp_path: Path) -> Path:
    """An experiment target built without the importer: a template, a manifest and a git repo.

    Nothing is surfaced or committed yet, so a decompose test depends on decompose alone.
    """
    target = tmp_path / "experiment"
    (target / "clo").mkdir(parents=True)
    (target / "template.json").write_bytes((FIXTURES / "t2i_api_expected.json").read_bytes())
    (target / "clo" / "manifest.json").write_text(
        json.dumps({"id": "experiment", "name": "experiment", "platform": "comfy-opt"})
    )
    git(target, "init", "--quiet")
    return target


def commit_all(repo: Path) -> None:
    git(repo, "add", "-A")
    git(
        repo,
        "-c", "user.name=test", "-c", "user.email=test@localhost", "-c", "commit.gpgsign=false",
        "commit", "--quiet", "--no-verify", "-m", "Baseline",
    )
