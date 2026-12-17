"""Helpers for tests that drive `clo evaluate` through the adapter against a scripted facade."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from clo.cli.app import app as clo_app
from typer.testing import CliRunner

import comfy_opt.adapter
from tests.support.models import ModelConnector
from tests.support.run_source import FakeRunSource

runner = CliRunner()


def use(monkeypatch: pytest.MonkeyPatch, source: FakeRunSource) -> ModelConnector:
    connector = ModelConnector(source)
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", connector)
    return connector


def evaluate(target: Path) -> Any:
    return runner.invoke(clo_app, ["evaluate", "-d", str(target), "-o", "json"])


def set_platform_config(target: Path, **config: Any) -> None:
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = config
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def evaluated(target: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run `clo evaluate` once: the evaluation `clo` printed and the manifest the run left."""
    result = evaluate(target)
    assert result.exit_code == 0, result.output
    evaluation: dict[str, Any] = json.loads(result.stdout)
    run_dir = Path(evaluation["details"]["run_dir"])
    manifest: dict[str, Any] = json.loads((run_dir / "manifest.json").read_text())
    return evaluation, manifest
