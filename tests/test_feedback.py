"""The judge's notes as the evaluation result's `feedback`, at the adapter's `evaluate`.

One block per distinct image, at most four, each note cut and the whole text bounded. Only the
judge's own words reach it: what the images show, never a path, an address or a key.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from clo.models.evaluation import ExecutionConfig, RunnerOutput

from tests.support.adapter import make_adapter, optimus_context
from tests.support.analyst_endpoint import (
    ANALYST_KEY,
    ANALYST_KEY_ENV,
    ISSUE,
    NOTE,
    PRESSURE,
    RATIONALE,
    FakeAnalystEndpoint,
    configure_analyst,
)
from tests.support.checks import fresh_target, write_goal
from tests.support.evidence import DECODED, build_replicas
from tests.support.goals import axis

pytestmark = pytest.mark.usefixtures("isolated_git")


@dataclass
class LongNotes(FakeAnalystEndpoint):
    """An analyst whose every note is far longer than the feedback keeps."""

    def answer(self, body: dict[str, Any]) -> dict[str, Any]:
        reply = super().answer(body)
        for finding in [*reply["axes"].values(), *reply["elements"].values()]:
            finding["rationale" if "rationale" in finding else "note"] = "x" * 400
        reply["improvement_pressure"] = "y" * 400
        return reply


def evaluated_feedback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, endpoint: FakeAnalystEndpoint, axes: int
) -> str:
    """The feedback `evaluate` returns for five distinct images judged by `endpoint`."""
    tmp_path.mkdir()
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis(f"axis{n}", 1) for n in range(axes)],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )
    configure_analyst(target, monkeypatch, endpoint)
    evidence, _ = build_replicas(
        tmp_path / "chain", [[("9", DECODED, f"image{n}")] for n in range(5)]
    )
    output = RunnerOutput(
        exit_code=0, stdout=evidence.logs, stderr=None, artifacts=evidence.to_artifacts()
    )
    config = ExecutionConfig(
        policy_path=target / "clo" / "policy.yaml",
        trace_dir=tmp_path / "traces",
        env={ANALYST_KEY_ENV: ANALYST_KEY},
    )
    result = make_adapter().evaluate(output, target, optimus_context(target).manifest, config)
    assert isinstance(result.feedback, str)
    return result.feedback


def test_feedback_carries_per_image_judge_notes_within_the_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    short = evaluated_feedback(
        tmp_path / "short",
        monkeypatch,
        FakeAnalystEndpoint(
            scores={"axis0": 0.4, "axis1": 0.9},
            detections={"apple": "absent", "text": "present"},
        ),
        axes=2,
    )
    long = evaluated_feedback(
        tmp_path / "long",
        monkeypatch,
        LongNotes(detections={"apple": "absent", "text": "present"}),
        axes=8,
    )

    assert short.startswith("Image 1 (blend 0.65):")
    assert "Image 4 (blend" in short and "Image 5" not in short
    assert f"axis0 0.4: {RATIONALE}" in short
    assert "axis1" not in short
    assert f"required apple is absent: {NOTE}" in short
    assert f"forbidden text is present: {NOTE}" in short
    assert f"improvement: {PRESSURE}" in short
    assert ISSUE not in short
    assert len(long) == 3000
    assert "x" * 201 not in long and "x" * 200 + "..." in long
