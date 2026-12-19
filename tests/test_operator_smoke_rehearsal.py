"""The operator's smoke tests, rehearsed offline.

The live smoke tests run only on the engineer's authorization, so a stale expectation in one is
found only when someone spends a live run. These tests call the smoke test functions themselves,
with an offline ComfyUI in place of the real one, so the operator steps and their stdout, stderr
and exit status are checked on every offline run. The last test runs the scaffold check in a real
child process to check the stream semantics the in-process runner only imitates.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import comfy_opt.adapter
import comfy_opt.cli
from tests.smoke import test_live_scaffold_check as live_scaffold
from tests.smoke import test_live_standalone_evaluation as live_standalone
from tests.smoke.operator import SEED_VALUE, final_error, pin_seeds
from tests.support.models import sd15_installed
from tests.support.offline_comfy import DIAGNOSTIC, OfflineComfy, OfflineConnector
from tests.support.targets import t2i_project
from tests.support.ui import FIXTURES

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def comfy(
    tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch
) -> OfflineComfy:
    """The offline server, wired in for imports and for the adapter, with the smoke inputs set."""
    server = OfflineComfy(sd15_installed())
    connector = OfflineConnector(server)
    monkeypatch.setattr(comfy_opt.cli, "_connect_comfy", connector)
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", connector)
    monkeypatch.setenv("COMFY_OPT_SMOKE_WORKFLOW", str(FIXTURES / "t2i_ui.json"))
    monkeypatch.setenv("COMFY_OPT_SMOKE_REPORT_DIR", str(tmp_path / "report"))
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    return server


def test_the_live_scaffold_check_passes_offline_and_reports_each_failure(
    tmp_path: Path, comfy: OfflineComfy
) -> None:
    live_scaffold.test_live_scaffold_check_on_a_converted_project(tmp_path)

    report = json.loads((tmp_path / "report" / "scaffold_check.json").read_text())
    assert report["sound"] == {"valid": True, "errors": []}
    assert len(report["unreachable"]["errors"]) == 1


def test_the_live_standalone_evaluation_passes_offline_with_one_seeded_submission(
    tmp_path: Path, comfy: OfflineComfy
) -> None:
    live_standalone.test_live_standalone_evaluation_of_a_converted_project(tmp_path)

    report = json.loads((tmp_path / "report" / "standalone_evaluation.json").read_text())
    assert report["seeds"] == {"3.seed": SEED_VALUE}
    [submitted] = comfy.submitted
    assert submitted["3"]["inputs"]["seed"] == SEED_VALUE
    retained = [o["file"] for r in report["manifest"]["replicas"] for o in r["outputs"]]
    assert len(retained) == 1


def test_the_smoke_seed_leaves_the_other_inputs_and_the_output_root_alone(
    tmp_path: Path, isolated_git: None
) -> None:
    target = t2i_project(tmp_path)
    manifest_path = target / "clo" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["platform_config"] = {"output_root": str(tmp_path / "elsewhere")}
    manifest_path.write_text(json.dumps(manifest))
    before = json.loads((target / "workflow.json").read_text())

    seeds = pin_seeds(target)

    after = json.loads((target / "workflow.json").read_text())
    assert seeds == ["3.seed"]
    assert after["3"]["inputs"]["seed"] == SEED_VALUE
    after["3"]["inputs"]["seed"] = before["3"]["inputs"]["seed"]
    assert after == before
    config = json.loads(manifest_path.read_text())["platform_config"]
    assert config == {"output_root": str(tmp_path / "elsewhere")}
    assert "seed_replicas: 1" in (target / "clo" / "policy.yaml").read_text()


@pytest.mark.parametrize(
    "stderr",
    [
        '{"code": "X", "message": "m", "details": null}\n',
        'warning: slow\n{"code": "X", "message": "m", "details": null}\n',
        'a\nb\n\n{"code": "X", "message": "m", "details": null}\n\n',
    ],
)
def test_the_final_structured_error_is_found_after_diagnostic_lines(stderr: str) -> None:
    assert final_error(stderr)["code"] == "X"


@pytest.mark.parametrize("stderr", ["", "\n", '{"code": "X", "message": "m"}\ntrailing text\n'])
def test_a_stream_without_a_final_structured_error_is_not_accepted(stderr: str) -> None:
    with pytest.raises((AssertionError, json.JSONDecodeError)):
        final_error(stderr)


def scaffold_process(target: Path, mode: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tests.support.operator_process", str(target), mode],
        capture_output=True,
        text=True,
        cwd=REPO,
        check=False,
    )


def test_a_real_process_ends_stderr_with_the_scaffold_error_after_its_diagnostics(
    tmp_path: Path, isolated_git: None
) -> None:
    target = t2i_project(tmp_path)

    sound = scaffold_process(target, "sound")
    down = scaffold_process(target, "unreachable")

    assert sound.returncode == 0, sound.stderr
    assert json.loads(sound.stdout) == {"valid": True, "errors": []}
    assert down.returncode == 1
    payload = json.loads(down.stdout)
    assert payload["valid"] is False and len(payload["errors"]) == 1
    assert "unreachable" in payload["errors"][0].lower()
    lines = down.stderr.splitlines()
    assert DIAGNOSTIC in down.stderr and len(lines) > 1
    error = final_error(down.stderr)
    assert error["code"] == "SCAFFOLD_INVALID"
    assert error["details"] == {"errors": payload["errors"]}
