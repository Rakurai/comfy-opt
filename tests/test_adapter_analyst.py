"""E8 to E11, E14 (partial) and the degraded-evaluation decision, through `clo evaluate`.

The analyst is the optional `platform_policy.analyst`. With none, or with its key unset or empty
for the evaluator, `clo evaluate` still renders, decodes and measures and reports the images
unjudged. ComfyUI is a scripted facade and the vision endpoint a fake behind httpx's mock
transport, so nothing leaves the process.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.support.analyst_endpoint import (
    ANALYST_KEY,
    ANALYST_KEY_ENV,
    ANALYST_MODEL,
    ANALYST_TEXTS,
    ANALYST_URL,
    FakeAnalystEndpoint,
    configure_analyst,
)
from tests.support.checks import fresh_target, write_goal
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, use

pytestmark = pytest.mark.usefixtures("isolated_git")

NO_MISSING = {
    "replica_failed": 0,
    "goal_missing": 0,
    "analyst_not_configured": 0,
    "analyst_key_missing": 0,
    "analyst_unavailable": 0,
    "analyst_malformed": 0,
    "not_judged": 0,
}
# The goal below has two checks (apple required, text forbidden); an unjudged run leaves both
# unverified and carries no metric of any kind.
UNVERIFIED = {"required.apple": "unverified", "forbidden.text": "unverified"}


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


def run(target: Path, monkeypatch: pytest.MonkeyPatch, run_id: str = "run-1") -> tuple[
    dict[str, Any], dict[str, Any], Path
]:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", run_id)
    result = evaluate(target)
    assert result.exit_code == 0, result.output
    evaluation: dict[str, Any] = json.loads(result.stdout)
    run_dir = target / "clo" / "output" / "evaluations" / run_id
    manifest: dict[str, Any] = json.loads((run_dir / "manifest.json").read_text())
    return evaluation, manifest, run_dir


def outputs_of(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for r in manifest["replicas"] for o in r["outputs"]]


# No analyst


def test_without_an_analyst_clo_evaluate_renders_measures_and_reports_the_images_unjudged(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = two_images(monkeypatch)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert len(source.submitted) == 4
    assert evaluation["judgment"] == "unjudged"
    assert evaluation["aggregate_metrics"] == {}
    assert evaluation["constraints"] == UNVERIFIED
    assert evaluation["evidence_ref"] == "evaluations/run-1"
    assert (manifest["state"], manifest["failure"], manifest["aggregates"]) == (
        "complete",
        None,
        {},
    )
    assert json.loads((run_dir / "status.json").read_text())["state"] == "complete"
    assert manifest["analyst_skipped"] == {"reason": "analyst_not_configured", "variable": None}
    assert evaluation["details"]["analyst_skipped"] == manifest["analyst_skipped"]
    for output in outputs_of(manifest):
        assert output["status"] == "evaluator_failed_with_image"
        assert output["metrics"] is not None
        assert (output["scores"], output["detections"]) == (None, None)
        assert output["missing_evidence"] == [{"kind": "analyst_not_configured", "target": None}]
    assert manifest["missing_evidence"] == {**NO_MISSING, "analyst_not_configured": 4}
    assert manifest["evaluator"]["components"]["analyst"] == "none"


def test_without_a_goal_every_output_and_check_names_goal_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", ANALYST_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    two_images(monkeypatch)

    target = fresh_target(tmp_path)
    (target / "goal.yaml").unlink(missing_ok=True)

    _, manifest, _ = run(target, monkeypatch)

    assert manifest["missing_evidence"] == {**NO_MISSING, "goal_missing": 4}
    for output in outputs_of(manifest):
        assert output["missing_evidence"] == [{"kind": "goal_missing", "target": None}]


@pytest.mark.parametrize("key", [None, ""], ids=["unset", "empty"])
def test_an_unset_or_empty_key_skips_the_analyst_and_names_only_the_variable(
    target: Path, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    two_images(monkeypatch)
    endpoint = configure_analyst(target, monkeypatch)
    if key is None:
        monkeypatch.delenv(ANALYST_KEY_ENV)
    else:
        monkeypatch.setenv(ANALYST_KEY_ENV, key)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert endpoint.requests == []
    skipped = {"reason": "analyst_key_missing", "variable": ANALYST_KEY_ENV}
    assert manifest["analyst_skipped"] == skipped
    assert manifest["state"] == "complete"
    assert evaluation["judgment"] == "unjudged"
    assert evaluation["aggregate_metrics"] == {}
    assert all(
        o["missing_evidence"] == [{"kind": "analyst_key_missing", "target": None}]
        for o in outputs_of(manifest)
    )


# A configured analyst


def test_a_configured_analyst_scores_every_axis_and_detects_every_element_once_per_group(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    endpoint = configure_analyst(
        target,
        monkeypatch,
        FakeAnalystEndpoint(
            scores={"adherence": 0.8, "realism": 0.4}, detections={"text": "absent"}
        ),
    )

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert len(endpoint.requests) == 2
    assert all(url == f"{ANALYST_URL}/chat/completions" for url in endpoint.urls)
    assert all(h["authorization"] == f"Bearer {ANALYST_KEY}" for h in endpoint.headers)
    assert all(body["model"] == ANALYST_MODEL for body in endpoint.requests)
    for output in outputs_of(manifest):
        assert output["status"] == "scored"
        assert output["scores"] == {"adherence": 0.8, "realism": 0.4}
        assert output["detections"] == {"apple": "present", "text": "absent"}
    assert evaluation["aggregate_metrics"] == pytest.approx(
        {
            "adherence": 0.8,
            "realism": 0.4,
            "weighted_blend": 0.7,
            "weighted_blend_std": 0.0,
        }
    )
    assert evaluation["judgment"] is None
    assert evaluation["constraints"] == {"required.apple": "passed", "forbidden.text": "passed"}
    assert manifest["evaluator"] == {
        "version": "pipeline-1",
        "kind": "pipeline",
        "components": {
            "analyst": "chat-vision",
            "analyst_model": ANALYST_MODEL,
            "analyst_prompt_version": "analyst-1",
            "metrics": "metrics-1",
        },
    }
    assert manifest.get("analyst_skipped") is None
    assert sorted(p.name for p in (run_dir / "analysis").iterdir()) == ["0.json", "1.json"]


def test_no_analyst_text_enters_the_manifests_numeric_part_or_the_result_but_its_feedback(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    configure_analyst(target, monkeypatch)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    numeric = json.dumps({k: v for k, v in manifest.items() if k != "prose"})
    analysis = (run_dir / "analysis" / "0.json").read_text()
    outside_feedback = json.dumps({k: v for k, v in evaluation.items() if k != "feedback"})
    for text in ANALYST_TEXTS:
        assert text in analysis
        assert text not in numeric
        assert text not in outside_feedback
    assert "THE-ANALYST-RATIONALE" in evaluation["feedback"]
    for record in (numeric, json.dumps(evaluation)):
        assert ANALYST_KEY not in record
