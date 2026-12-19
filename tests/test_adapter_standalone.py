"""R4, R5, R6, R7: `clo evaluate` through the adapter, against a scripted facade.

Optimus's `clo evaluate` calls the adapter's `run` and then `evaluate` on the target's current
state; it passes no output directory and no run identity. comfy-opt therefore mints a run id (or
takes one the consumer supplies in `COMFY_OPT_RUN_ID`, which the manifest declares for the
standalone runner), claims `<output_root>/evaluations/<id>`, and reports the id in the
evaluation's `details`. A run that cannot execute ends in optimus's `PLATFORM_FAILED` or
`RUN_FAILED` error, and the adapter's own message makes the cause clear. The output root is
`platform_config.output_root` and defaults to `clo/output`, which a started project excludes
from Git.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError
from tests.support.checks import fresh_target
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, use

DEFAULT_REPLICAS = 4


@pytest.fixture
def target(tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    return fresh_target(tmp_path)


def test_a_reused_id_is_refused_the_second_time_and_the_first_run_is_untouched(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "once")
    source = FakeRunSource()
    use(monkeypatch, source)
    assert evaluate(target).exit_code == 0
    run_dir = target / "clo" / "output" / "evaluations" / "once"
    before = {p.name: p.read_bytes() for p in run_dir.iterdir() if p.is_file()}

    again = evaluate(target)

    assert again.exit_code == 1
    error = json.loads(again.stderr)
    assert error["code"] == "PLATFORM_FAILED"
    assert "'once'" in error["message"] and "in use" in error["message"]
    assert {p.name: p.read_bytes() for p in run_dir.iterdir() if p.is_file()} == before
    assert len(source.submitted) == DEFAULT_REPLICAS


def test_an_unreachable_comfyui_fails_the_run_before_submission_with_a_clear_error(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "down")
    source = FakeRunSource(faults={"check_reachable": ComfyUnreachableError("connection refused")})
    use(monkeypatch, source)

    result = evaluate(target)

    assert result.exit_code == 1
    error = json.loads(result.stderr)
    assert error["code"] == "PLATFORM_FAILED"
    assert "unreachable" in error["message"].lower() and "localhost:8188" in error["message"]
    assert source.submitted == []
    down = target / "clo" / "output" / "evaluations" / "down"
    status = json.loads((down / "status.json").read_text())
    assert status["state"] == "failed"
    assert status["failure"]["phase"] == "unreachable"
