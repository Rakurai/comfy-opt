"""E14 on the pinned `3e068cc` contract: output checks in the evaluation result `clo` receives.

The pinned result has `aggregate_metrics`, `evaluator_version` and `details`. The adapter adds the
counts `checks.required_failed` and `checks.required_unverified` (aggregate checks, required and
forbidden alike, since optimus counts a result feasible only when every constraint passed) to
`aggregate_metrics` when the goal has checks, and `constraints`, `evidence_ref`,
`evaluator_version` and `replica_count` to `details`. ComfyUI is a scripted facade and the analyst
a fake endpoint, so nothing leaves the process. Every batch here has one expected output per
replica, so `replica_count` reads the same by replicas and by output slots.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from clo.models.evaluation import RunnerOutput

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from tests.support.adapter import make_adapter, optimus_context
from tests.support.analyst_endpoint import ANALYST_TEXTS, FakeAnalystEndpoint, configure_analyst
from tests.support.checks import fresh_target, write_goal
from tests.support.evidence import DECODED, build_replicas
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluated, use

pytestmark = pytest.mark.usefixtures("isolated_git")

ALL_UNVERIFIED_COUNTS = {"checks.required_failed": 0.0, "checks.required_unverified": 2.0}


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


def test_a_batch_with_a_failed_and_an_unverified_check_reports_both_as_counts_and_constraints(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "consumer-5")
    monkeypatch.setattr(time, "sleep", lambda _: None)
    two_images(monkeypatch)
    # The first group's three requests all fail, so replicas 0 and 1 are unjudged; the second
    # group is judged with the apple absent and the text absent.
    endpoint = FakeAnalystEndpoint(
        replies=["unreachable"] * 3, detections={"apple": "absent", "text": "absent"}
    )
    configure_analyst(target, monkeypatch, endpoint)

    evaluation, manifest = evaluated(target)

    assert evaluation["aggregate_metrics"] == pytest.approx(
        {
            "adherence": 0.5,
            "realism": 0.5,
            "weighted_blend": 0.5,
            "weighted_blend_std": 0.0,
            "checks.required_failed": 1.0,
            "checks.required_unverified": 1.0,
        }
    )
    details = evaluation["details"]
    assert details["constraints"] == {"required.apple": "failed", "forbidden.text": "unverified"}
    assert details["constraints"] == constraints_in(manifest)
    assert details["evidence_ref"] == "evaluations/consumer-5"
    assert details["evaluator_version"] == evaluation["evaluator_version"] == "pipeline-1"
    assert details["replica_count"] == {"scored": 2, "decoded": 4, "total": 4}
    assert (details["instability"]["scored"], details["instability"]["total"]) == (2, 4)
    assert details["seed_strategy"]["label"] == "random"
    assert details["run_id"] == "consumer-5"
    assert Path(details["run_dir"]).name == "consumer-5"
    assert manifest["state"] == "complete"


def test_the_counts_live_in_the_result_only_and_never_in_the_manifests_aggregates(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    configure_analyst(target, monkeypatch, FakeAnalystEndpoint(detections={"text": "absent"}))

    evaluation, manifest = evaluated(target)

    assert evaluation["aggregate_metrics"]["checks.required_failed"] == 0.0
    assert evaluation["aggregate_metrics"]["checks.required_unverified"] == 0.0
    assert set(manifest["aggregates"]) == {
        "adherence",
        "realism",
        "weighted_blend",
        "weighted_blend_std",
    }
    assert evaluation["details"]["constraints"] == {
        "required.apple": "passed",
        "forbidden.text": "passed",
    }


def test_with_no_analyst_every_constraint_is_unverified_and_nothing_was_scored(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)

    evaluation, manifest = evaluated(target)

    assert evaluation["aggregate_metrics"] == ALL_UNVERIFIED_COUNTS
    details = evaluation["details"]
    assert details["constraints"] == {
        "required.apple": "unverified",
        "forbidden.text": "unverified",
    }
    assert details["replica_count"] == {"scored": 0, "decoded": 4, "total": 4}
    assert details["analyst_skipped"] == manifest["analyst_skipped"]
    assert (manifest["state"], manifest["aggregates"]) == ("complete", {})


def test_a_replica_that_failed_leaves_its_checks_unverified_and_is_counted_in_replica_count(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = ExecutionError("3", "KSampler", "THE-RUNTIME-TEXT", "OutOfMemoryError", True)
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    use(monkeypatch, FakeRunSource(outcomes=outcomes))
    configure_analyst(target, monkeypatch, FakeAnalystEndpoint(detections={"text": "absent"}))

    evaluation, manifest = evaluated(target)

    details = evaluation["details"]
    assert details["replica_count"] == {"scored": 3, "decoded": 3, "total": 4}
    assert details["constraints"] == {
        "required.apple": "unverified",
        "forbidden.text": "unverified",
    }
    assert evaluation["aggregate_metrics"]["checks.required_unverified"] == 2.0
    assert evaluation["aggregate_metrics"]["checks.required_failed"] == 0.0
    assert constraints_in(manifest) == details["constraints"]
    assert "THE-RUNTIME-TEXT" not in json.dumps(evaluation)


def test_a_failed_run_reports_every_check_unverified_beside_its_failure(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rejection = ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow: bad ckpt")
    use(monkeypatch, FakeRunSource(faults={"submit": rejection}))

    evaluation, _ = evaluated(target)

    assert evaluation["aggregate_metrics"] == ALL_UNVERIFIED_COUNTS
    assert evaluation["details"]["constraints"] == {
        "required.apple": "unverified",
        "forbidden.text": "unverified",
    }
    assert evaluation["details"]["failure"]["phase"] == "submit"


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

    assert evaluation["details"]["constraints"] == {}
    assert set(evaluation["aggregate_metrics"]) == {
        "adherence",
        "weighted_blend",
        "weighted_blend_std",
    }


def test_no_analyst_prose_enters_the_result_through_the_checks(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_images(monkeypatch)
    configure_analyst(target, monkeypatch)

    evaluation, _ = evaluated(target)

    for text in ANALYST_TEXTS:
        assert text not in json.dumps(evaluation)


# Iteration path: the adapter called with a run directory outside the output root


def test_an_iteration_run_maps_the_same_fields_with_an_absolute_evidence_reference(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure_analyst(
        target, monkeypatch, FakeAnalystEndpoint(detections={"apple": "present", "text": "present"})
    )
    evidence, run = build_replicas(tmp_path / "chain", [[("9", DECODED)], [("9", DECODED)]])
    output = RunnerOutput(
        exit_code=0, stdout=evidence.logs, stderr=None, artifacts=evidence.to_artifacts()
    )

    result = make_adapter().evaluate(output, target, optimus_context(target).manifest)

    assert result.details is not None
    assert result.details["evidence_ref"] == str(run.path)
    assert Path(str(result.details["evidence_ref"])).is_absolute()
    assert result.details["constraints"] == {"required.apple": "passed", "forbidden.text": "failed"}
    assert result.details["replica_count"] == {"scored": 2, "decoded": 2, "total": 2}
    assert result.evaluator_version == result.details["evaluator_version"] == "pipeline-1"
    assert result.aggregate_metrics["checks.required_failed"] == 1.0
    assert result.aggregate_metrics["checks.required_unverified"] == 0.0
    assert result.aggregate_metrics["weighted_blend"] == pytest.approx(0.5)
    json.dumps(result.details)
