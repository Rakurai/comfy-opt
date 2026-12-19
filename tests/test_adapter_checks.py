"""E14 on the reviewed optimus contract: output checks in the evaluation result `clo` receives.

The result's native fields carry the evidence: `aggregate_metrics` are the manifest's aggregates,
`constraints` holds each aggregate check's status (required and forbidden alike, since optimus
counts a result feasible only when every constraint passed), and `evidence_ref` and
`evaluator_version` name the run and the evaluator. No synthetic count joins the metrics and no
constraint, reference or version is repeated in `details`, which keeps diagnostics only.
ComfyUI is a scripted facade and the analyst a fake endpoint, so nothing leaves the process.
Every batch here has one expected output per replica, so `replica_count` reads the same by
replicas and by output slots.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from tests.support.analyst_endpoint import (
    ANALYST_KEY_ENV,
    FakeAnalystEndpoint,
    configure_analyst,
)
from tests.support.checks import fresh_target, write_goal
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluated, use

pytestmark = pytest.mark.usefixtures("isolated_git")

ALL_UNVERIFIED = {"required.apple": "unverified", "forbidden.text": "unverified"}


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", ANALYST_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 3), axis("realism", 1)],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )
    return target


def two_images(monkeypatch: pytest.MonkeyPatch) -> FakeRunSource:
    """Four replicas whose outputs are two distinct images, each rendered twice."""
    names = [{"9": (f"{name}.png",)} for name in ("a", "a", "b", "b")]
    files = {"a.png": png_bytes(colour=(10, 10, 10)), "b.png": png_bytes(colour=(240, 240, 240))}
    source = FakeRunSource(outputs_by_run=names, file_bytes=files)
    use(monkeypatch, source)
    return source


def constraints_in(manifest: dict[str, Any]) -> dict[str, str]:
    return {name: entry["status"] for name, entry in manifest["checks"].items()}


# Standalone: `clo evaluate`


def test_a_replica_that_failed_leaves_its_checks_unverified_and_is_counted_in_replica_count(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = ExecutionError("3", "KSampler", "THE-RUNTIME-TEXT", "OutOfMemoryError")
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    use(monkeypatch, FakeRunSource(outcomes=outcomes))
    configure_analyst(target, monkeypatch, FakeAnalystEndpoint(detections={"text": "absent"}))

    evaluation, manifest = evaluated(target)

    assert evaluation["details"]["replica_count"] == {"scored": 3, "decoded": 3, "total": 4}
    assert evaluation["constraints"] == ALL_UNVERIFIED
    assert not [name for name in evaluation["aggregate_metrics"] if name.startswith("checks.")]
    assert constraints_in(manifest) == evaluation["constraints"]
    assert "THE-RUNTIME-TEXT" not in json.dumps(evaluation)


def test_a_goal_with_no_required_or_forbidden_element_has_no_constraints_and_no_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID"):
        monkeypatch.delenv(name, raising=False)
    plain = fresh_target(tmp_path)
    write_goal(plain, axes=[axis("adherence", 1)], optional_elements=["rug"])
    use(monkeypatch, FakeRunSource())
    configure_analyst(plain, monkeypatch)

    evaluation, _ = evaluated(plain)

    assert evaluation["constraints"] == {}
    assert set(evaluation["aggregate_metrics"]) == {
        "adherence",
        "weighted_blend",
        "weighted_blend_std",
    }


# Evaluation of a run kept outside the output root, with the context optimus supplies
