"""E14 on a failed evaluation: what `clo evaluate` reports when a run fails.

Optimus scores only a run the adapter calls comparable, so a run with no decoded output (a
rejected graph, a runtime error, undecodable files) ends in optimus's `RUN_FAILED` error and the
run's cause stays in its `status.json`. A run whose images decoded but could not be judged
(the analyst broke down) is an evaluator failure with no measurement: it exits nonzero and keeps
its images and statuses. Either way the diagnostic prose is in the run's own records and never in
what `clo` prints. ComfyUI is a scripted facade and the analyst a fake endpoint, so nothing
leaves the process.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from tests.support.analyst_endpoint import FakeAnalystEndpoint, configure_analyst
from tests.support.checks import fresh_target, write_goal
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, use

pytestmark = pytest.mark.usefixtures("isolated_git")

IDENTIFIERS = ("phase", "code", "node_id")
RUN_ID = "failing"

type Arrange = Callable[[Path, pytest.MonkeyPatch], None]


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "TEST_LOCAL_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COMFY_OPT_RUN_ID", RUN_ID)
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 3), axis("realism", 1)],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )
    return target


def submit_rejected(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rejection = ComfyOptError("comfy_rejected", "ComfyUI rejected it: SUBMIT-DIAGNOSTIC")
    use(monkeypatch, FakeRunSource(faults={"submit": rejection}))


def runtime_error(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    error = ExecutionError("3", "KSampler", "RUNTIME-DIAGNOSTIC", "OutOfMemoryError")
    use(monkeypatch, FakeRunSource(outcome=RunOutcome("prompt-1", "error", error)))


def undecodable_output(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, FakeRunSource(file_bytes={"ComfyUI_00001_.png": b"not an image"}))


def analyst_unreachable(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = [{"9": (f"{name}.png",)} for name in ("a", "a", "b", "b")]
    files = {"a.png": png_bytes(colour=(10, 10, 10)), "b.png": png_bytes(colour=(240, 240, 240))}
    use(monkeypatch, FakeRunSource(outputs_by_run=names, file_bytes=files))
    configure_analyst(target, monkeypatch, FakeAnalystEndpoint(replies=["unreachable"] * 6))
    monkeypatch.setattr(time, "sleep", lambda _: None)


# Each case: how the run fails, the identifiers its status keeps, and a diagnostic fragment the
# run's own records hold and what `clo` prints must not.
FAILED_PATHS: list[Any] = [
    pytest.param(
        submit_rejected,
        {"phase": "submit", "code": "comfy_rejected", "node_id": None},
        "SUBMIT-DIAGNOSTIC",
        "RUN_FAILED",
        id="submit-rejected",
    ),
    pytest.param(
        runtime_error,
        {"phase": "runtime", "code": "OutOfMemoryError", "node_id": "3"},
        "RUNTIME-DIAGNOSTIC",
        "RUN_FAILED",
        id="runtime-error",
    ),
    pytest.param(
        undecodable_output,
        {"phase": "decode", "code": None, "node_id": None},
        "no output decoded",
        "RUN_FAILED",
        id="no-output-decoded",
    ),
]


@pytest.mark.parametrize(("arrange", "identifiers", "diagnostic", "code"), FAILED_PATHS)
def test_a_failed_run_exits_nonzero_with_its_cause_in_the_status_file_alone(
    target: Path,
    monkeypatch: pytest.MonkeyPatch,
    arrange: Arrange,
    identifiers: dict[str, str | None],
    diagnostic: str,
    code: str,
) -> None:
    arrange(target, monkeypatch)

    result = evaluate(target)

    assert result.exit_code == 1
    assert json.loads(result.stderr)["code"] == code
    assert diagnostic not in result.stdout + result.stderr
    run_dir = target / "clo" / "output" / "evaluations" / RUN_ID
    status = json.loads((run_dir / "status.json").read_text())
    assert status["state"] == "failed"
    assert {key: status["failure"].get(key) for key in IDENTIFIERS} == identifiers
    assert diagnostic in status["failure"]["message"]


def test_an_analyst_that_breaks_down_fails_the_evaluation_and_keeps_images_and_statuses(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    analyst_unreachable(target, monkeypatch)

    result = evaluate(target)

    assert result.exit_code == 1
    assert json.loads(result.stderr)["code"] in {"NO_MEASUREMENT", "EVALUATOR_FAILED"}
    run_dir = target / "clo" / "output" / "evaluations" / RUN_ID
    manifest = json.loads((run_dir / "manifest.json").read_text())
    outputs = [o for r in manifest["replicas"] for o in r["outputs"]]
    assert len(outputs) == 4
    assert {o["status"] for o in outputs} == {"evaluator_failed_with_image"}
    assert all((run_dir / o["file"]).is_file() for o in outputs)
    assert manifest["state"] == "failed"
    assert (manifest["failure"]["phase"], manifest["failure"]["code"]) == (None, "evaluator_failed")
    assert manifest["aggregates"] == {}
    assert "No output could be scored" in manifest["prose"]["failure"]
    assert "No output could be scored" not in result.stdout + result.stderr
