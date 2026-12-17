"""E14 on a failed evaluation: the result `clo` receives carries no diagnostic prose.

The failure's phase, code and failed node stay in the result's `details["failure"]`, beside the
output statuses. The failure's message is free text: it lives in `status.json` and under the
manifest's `prose`, and never in the result. ComfyUI is a scripted facade and the analyst a fake
endpoint, so nothing leaves the process.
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
from tests.support.standalone import evaluated, use

pytestmark = pytest.mark.usefixtures("isolated_git")

IDENTIFIERS = ("phase", "code", "node_id")

type Arrange = Callable[[Path, pytest.MonkeyPatch], None]


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", "TEST_LOCAL_KEY"):
        monkeypatch.delenv(name, raising=False)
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
    error = ExecutionError("3", "KSampler", "RUNTIME-DIAGNOSTIC", "OutOfMemoryError", True)
    use(monkeypatch, FakeRunSource(outcome=RunOutcome("prompt-1", "error", error)))


def undecodable_output(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, FakeRunSource(file_bytes={"ComfyUI_00001_.png": b"not an image"}))


def analyst_unreachable(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = [{"9": (f"{name}.png",)} for name in ("a", "a", "b", "b")]
    files = {"a.png": png_bytes(colour=(10, 10, 10)), "b.png": png_bytes(colour=(240, 240, 240))}
    use(monkeypatch, FakeRunSource(outputs_by_run=names, file_bytes=files))
    configure_analyst(target, monkeypatch, FakeAnalystEndpoint(replies=["unreachable"] * 6))
    monkeypatch.setattr(time, "sleep", lambda _: None)


# Each case: how the run fails, the identifiers the result keeps, and a diagnostic fragment the
# run's own records hold and the result must not.
FAILED_PATHS: list[Any] = [
    pytest.param(
        submit_rejected,
        {"phase": "submit", "code": "comfy_rejected", "node_id": None},
        "SUBMIT-DIAGNOSTIC",
        id="submit-rejected",
    ),
    pytest.param(
        runtime_error,
        {"phase": "runtime", "code": "OutOfMemoryError", "node_id": "3"},
        "RUNTIME-DIAGNOSTIC",
        id="runtime-error",
    ),
    pytest.param(
        undecodable_output,
        {"phase": "decode", "code": None, "node_id": None},
        "no output decoded",
        id="no-output-decoded",
    ),
    pytest.param(
        analyst_unreachable,
        {"phase": None, "code": "evaluator_failed", "node_id": None},
        "No output could be scored",
        id="analyst-failing",
    ),
]


@pytest.mark.parametrize(("arrange", "identifiers", "diagnostic"), FAILED_PATHS)
def test_a_failed_evaluation_keeps_its_identifiers_and_no_diagnostic_prose_in_the_result(
    target: Path,
    monkeypatch: pytest.MonkeyPatch,
    arrange: Arrange,
    identifiers: dict[str, str | None],
    diagnostic: str,
) -> None:
    arrange(target, monkeypatch)

    evaluation, manifest = evaluated(target)

    failure = evaluation["details"]["failure"]
    assert {key: failure.get(key) for key in IDENTIFIERS} == identifiers
    assert "message" not in failure
    assert diagnostic not in json.dumps(evaluation)
    assert manifest["state"] == "failed"
    assert (manifest["failure"]["phase"], manifest["failure"]["code"]) == (
        identifiers["phase"],
        identifiers["code"],
    )


@pytest.mark.parametrize(("arrange", "identifiers", "diagnostic"), FAILED_PATHS)
def test_the_diagnostic_stays_in_the_status_file_and_the_manifests_prose(
    target: Path,
    monkeypatch: pytest.MonkeyPatch,
    arrange: Arrange,
    identifiers: dict[str, str | None],
    diagnostic: str,
) -> None:
    arrange(target, monkeypatch)

    evaluation, manifest = evaluated(target)

    run_dir = Path(evaluation["details"]["run_dir"])
    status = json.loads((run_dir / "status.json").read_text())
    assert diagnostic in status["failure"]["message"]
    assert diagnostic in manifest["prose"]["failure"]
    numeric = json.dumps({key: value for key, value in manifest.items() if key != "prose"})
    assert diagnostic not in numeric


def test_a_failed_evaluation_keeps_its_output_statuses_and_metric_semantics(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    analyst_unreachable(target, monkeypatch)

    evaluation, manifest = evaluated(target)

    statuses = set(evaluation["details"]["outputs"].values())
    assert len(evaluation["details"]["outputs"]) == 4
    assert statuses == {"evaluator_failed_with_image"}
    assert evaluation["aggregate_metrics"] == {
        "checks.required_failed": 0.0,
        "checks.required_unverified": 2.0,
    }
    assert manifest["aggregates"] == {}
