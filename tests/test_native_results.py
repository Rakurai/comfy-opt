"""R2 and R4: what `clo evaluate` reports for an unjudged run and for a score of zero.

Optimus's result has a place for each fact, so the adapter uses it. Images retained with no analyst
are `judgment: "unjudged"` with no metric of any kind (the objective measurements stay per output
in the manifest) and name their evidence. A configured analyst that scores every axis zero
reports a measurement: zero is a primary metric, kept, and the result is not unjudged. Expected
digests are hashed from the bytes the scripted ComfyUI serves, not read back from the manifest.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tests.support.analyst_endpoint import FakeAnalystEndpoint, configure_analyst
from tests.support.checks import fresh_target, write_goal
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, use

pytestmark = pytest.mark.usefixtures("isolated_git")

RUN_ID = "native-1"
DARK = png_bytes(colour=(10, 10, 10))
LIGHT = png_bytes(colour=(240, 240, 240))


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "TEST_LOCAL_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COMFY_OPT_RUN_ID", RUN_ID)
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("quality", 1)])
    return target


def two_images(monkeypatch: pytest.MonkeyPatch) -> None:
    """Four replicas of two distinct images, each rendered twice."""
    names = [{"9": (f"{name}.png",)} for name in ("dark", "dark", "light", "light")]
    use(
        monkeypatch,
        FakeRunSource(outputs_by_run=names, file_bytes={"dark.png": DARK, "light.png": LIGHT}),
    )


def evaluated(target: Path) -> tuple[dict[str, Any], dict[str, Any], Path]:
    result = evaluate(target)
    assert result.exit_code == 0, result.output
    run_dir = target / "clo" / "output" / "evaluations" / RUN_ID
    manifest = json.loads((run_dir / "manifest.json").read_text())
    return json.loads(result.stdout), manifest, run_dir


def test_unjudged_images_are_retained_with_their_digests_and_named_as_the_evidence(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)

    evaluation, manifest, run_dir = evaluated(target)

    assert evaluation["judgment"] == "unjudged"
    assert evaluation["aggregate_metrics"] == {}
    assert evaluation["unusable_metrics"] == {}
    assert evaluation["evidence_ref"] == f"evaluations/{RUN_ID}"
    outputs = [o for r in manifest["replicas"] for o in r["outputs"]]
    assert len(outputs) == 4
    expected = [DARK, DARK, LIGHT, LIGHT]
    for output, served in zip(outputs, expected, strict=True):
        assert not Path(output["file"]).is_absolute()
        retained = (run_dir / output["file"]).read_bytes()
        assert retained == served
        assert output["sha256"] == hashlib.sha256(served).hexdigest()
        assert output["metrics"] is not None  # the objective observations are kept
        assert output["scores"] is None


def test_a_zero_primary_score_is_a_measurement_and_not_an_unjudged_result(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    configure_analyst(target, monkeypatch, FakeAnalystEndpoint(score=0.0))

    evaluation, manifest, _ = evaluated(target)

    assert evaluation["judgment"] is None
    assert evaluation["aggregate_metrics"]["weighted_blend"] == 0.0
    assert evaluation["aggregate_metrics"]["quality"] == 0.0
    assert evaluation["unusable_metrics"] == {}
    assert manifest["aggregates"]["weighted_blend"] == 0.0
