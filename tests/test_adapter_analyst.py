"""E8 to E11, E14 (partial) and the degraded-evaluation decision, through `clo evaluate`.

The analyst is role `visual_analyst` on the local tier of `platform_config.role_endpoints`. With
no endpoint, or an unset or empty key, `clo evaluate` still renders, decodes and measures and
judges nothing. ComfyUI is a scripted facade and the vision endpoint a fake behind httpx's mock
transport, so nothing leaves the process.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from tests.support.analyst_endpoint import (
    ANALYST_TEXTS,
    FakeAnalystEndpoint,
    audit_lines,
    configure_analyst,
)
from tests.support.checks import SECRET, fresh_target, write_goal, write_sidecar
from tests.support.goals import axis
from tests.support.optimize import (
    FRONTIER_URL,
    LOCAL_KEY,
    LOCAL_KEY_ENV,
    LOCAL_MODEL,
    LOCAL_URL,
)
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, use

pytestmark = pytest.mark.usefixtures("isolated_git")

NO_MISSING = {
    "replica_failed": 0,
    "analyst_not_configured": 0,
    "analyst_unavailable": 0,
    "analyst_malformed": 0,
    "not_judged": 0,
}
# The goal below has two checks (apple required, text forbidden); an unjudged run leaves both
# unverified, so the result carries those counts and still no axis aggregate or blend.
UNJUDGED_CHECK_COUNTS = {"checks.required_failed": 0.0, "checks.required_unverified": 2.0}


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", LOCAL_KEY_ENV):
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
    run_dir = target / "output" / "evaluations" / run_id
    manifest: dict[str, Any] = json.loads((run_dir / "manifest.json").read_text())
    return evaluation, manifest, run_dir


def outputs_of(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for r in manifest["replicas"] for o in r["outputs"]]


# No analyst


def test_without_role_endpoints_clo_evaluate_renders_measures_and_judges_nothing(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = two_images(monkeypatch)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert len(source.submitted) == 4
    assert evaluation["aggregate_metrics"] == UNJUDGED_CHECK_COUNTS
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
    assert audit_lines(run_dir) == []


@pytest.mark.parametrize("key", [None, ""], ids=["unset", "empty"])
def test_an_unset_or_empty_key_skips_the_analyst_and_names_only_the_variable(
    target: Path, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    two_images(monkeypatch)
    endpoint = configure_analyst(target, monkeypatch)
    if key is None:
        monkeypatch.delenv(LOCAL_KEY_ENV)
    else:
        monkeypatch.setenv(LOCAL_KEY_ENV, key)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert endpoint.requests == []
    skipped = {"reason": "analyst_key_missing", "variable": LOCAL_KEY_ENV}
    assert manifest["analyst_skipped"] == skipped
    assert manifest["state"] == "complete"
    assert evaluation["aggregate_metrics"] == UNJUDGED_CHECK_COUNTS
    assert all(
        o["missing_evidence"] == [{"kind": "analyst_not_configured", "target": None}]
        for o in outputs_of(manifest)
    )
    assert audit_lines(run_dir) == []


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
    assert all(url == f"{LOCAL_URL}/chat/completions" for url in endpoint.urls)
    assert all(h["authorization"] == f"Bearer {LOCAL_KEY}" for h in endpoint.headers)
    assert all(body["model"] == LOCAL_MODEL for body in endpoint.requests)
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
            "checks.required_failed": 0.0,
            "checks.required_unverified": 0.0,
        }
    )
    assert manifest["evaluator"] == {
        "version": "pipeline-1",
        "kind": "pipeline",
        "components": {
            "analyst": "chat-vision",
            "analyst_model": LOCAL_MODEL,
            "analyst_prompt_version": "analyst-1",
            "metrics": "metrics-1",
        },
    }
    assert manifest.get("analyst_skipped") is None
    assert audit_lines(run_dir) == [
        {"role": "visual_analyst", "endpoint": LOCAL_URL, "endpoint_tier": "local", "outcome": "ok"}
    ] * 2
    assert sorted(p.name for p in (run_dir / "analysis").iterdir()) == ["0.json", "1.json"]


def test_an_unreachable_analyst_leaves_every_output_unscored_and_the_run_failed(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    endpoint = configure_analyst(
        target, monkeypatch, FakeAnalystEndpoint(replies=["unreachable"] * 6)
    )
    waits: list[float] = []
    monkeypatch.setattr(time, "sleep", waits.append)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert len(endpoint.requests) == 6
    assert waits == [2.0, 4.0, 2.0, 4.0]
    for output in outputs_of(manifest):
        assert output["status"] == "evaluator_failed_with_image"
        assert output["missing_evidence"] == [{"kind": "analyst_unavailable", "target": None}]
    assert manifest["state"] == "failed"
    assert manifest["failure"]["code"] == "evaluator_failed"
    assert evaluation["aggregate_metrics"] == UNJUDGED_CHECK_COUNTS
    assert [line["outcome"] for line in audit_lines(run_dir)] == ["transient"] * 6


def test_the_result_carries_its_evidence_reference_and_evaluator_version(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    configure_analyst(target, monkeypatch)

    evaluation, _, _ = run(target, monkeypatch, run_id="consumer-7")

    assert evaluation["evaluator_version"] == "pipeline-1"
    assert evaluation["details"]["evaluator_version"] == "pipeline-1"
    assert evaluation["details"]["evidence_ref"] == "evaluations/consumer-7"


def test_trusted_descriptions_reach_the_analyst_request_and_no_record(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    write_sidecar(target, axis_descriptions={"adherence": SECRET})
    endpoint = configure_analyst(target, monkeypatch)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    assert SECRET in endpoint.user_text()
    assert SECRET not in json.dumps(manifest)
    assert SECRET not in json.dumps(evaluation)
    assert SECRET not in (run_dir / "trust_audit.jsonl").read_text()


def test_no_analyst_text_or_key_enters_the_manifests_numeric_part_or_the_result(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    configure_analyst(target, monkeypatch)

    evaluation, manifest, run_dir = run(target, monkeypatch)

    numeric = json.dumps({k: v for k, v in manifest.items() if k != "prose"})
    analysis = (run_dir / "analysis" / "0.json").read_text()
    for text in ANALYST_TEXTS:
        assert text in analysis
        assert text not in numeric
        assert text not in json.dumps(evaluation)
    for record in (numeric, json.dumps(evaluation), (run_dir / "trust_audit.jsonl").read_text()):
        assert LOCAL_KEY not in record
        assert FRONTIER_URL not in record


def test_the_analyst_request_timeout_comes_from_platform_config(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import comfy_opt.standalone_run

    two_images(monkeypatch)
    endpoint = configure_analyst(target, monkeypatch, analyst_timeout_s=30)
    asked: list[float] = []

    def client(timeout_s: float) -> Any:
        asked.append(timeout_s)
        return endpoint.client(timeout_s)

    monkeypatch.setattr(comfy_opt.standalone_run, "open_analyst_http", client, raising=False)

    run(target, monkeypatch)

    assert asked and set(asked) == {30}


def test_the_analyst_timeout_defaults_to_two_minutes_and_must_be_positive() -> None:
    from pydantic import ValidationError

    from comfy_opt.core.platform_schemas import PlatformConfig

    assert PlatformConfig.model_validate({}).model_dump()["analyst_timeout_s"] == 120
    with pytest.raises(ValidationError):
        PlatformConfig.model_validate({"analyst_timeout_s": 0})
