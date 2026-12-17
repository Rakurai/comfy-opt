"""R2 and R4: the runner's evidence, its artifact encoding, and the comparable-output test.

`comparable` is true only when no failure was recorded and at least one output decoded
cleanly; the failure-evaluator route keys on that signal alone (ADR-0012).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_record import (
    Failure,
    OutputEvidence,
    ReferenceRecord,
    ReplicaEvidence,
    RunEvidence,
    SeedStrategy,
)


def out(node_id: str = "9", index: int = 0, **fields: Any) -> OutputEvidence:
    defaults: dict[str, Any] = {"file": "outputs/f.png", "sha256": "ab", "decoded": True}
    return OutputEvidence(node_id=node_id, output_index=index, **{**defaults, **fields})


def evidence(
    *outputs: OutputEvidence, failure: Failure | None = None, logs: str | None = "line"
) -> RunEvidence:
    return RunEvidence(
        run_id="r1",
        run_dir="/tmp/r1",
        graph_sha256="g" * 64,
        prompt_id="p1",
        replicas=(ReplicaEvidence(index=0, seeds={"3.seed": 42}, outputs=outputs),),
        references=(
            ReferenceRecord(
                slot="ref", node_id="10", image="input/ref.png", sha256="c", uploaded_as="s.png"
            ),
        ),
        failure=failure,
        logs=logs,
    )


@pytest.mark.parametrize(
    ("label", "run", "expected"),
    [
        ("accepted and decoded", evidence(out()), True),
        (
            "one of two outputs decoded",
            evidence(out("9"), out("20", decoded=False, error="x")),
            True,
        ),
        (
            "rejected at submit",
            evidence(failure=Failure(phase="submit", code="comfy_rejected", message="m")),
            False,
        ),
        (
            "runtime error",
            evidence(
                out(file=None, sha256=None, decoded=False, missing=True),
                failure=Failure(phase="runtime", message="boom", node_id="3"),
            ),
            False,
        ),
        (
            "decoded output but a failure phase was recorded",
            evidence(out(), failure=Failure(phase="mcp", message="late")),
            False,
        ),
        (
            "output missing",
            evidence(out(file=None, sha256=None, decoded=False, missing=True)),
            False,
        ),
        ("output undecodable", evidence(out(decoded=False, error="truncated")), False),
        ("no expected outputs at all", evidence(), False),
    ],
)
def test_comparable_output_for_each_branch(label: str, run: RunEvidence, expected: bool) -> None:
    assert run.comparable is expected, label


def test_the_artifact_bag_is_json_strings_under_stable_keys() -> None:
    bag = evidence(out()).to_artifacts()

    assert set(bag) == {"run", "replicas"}
    assert all(isinstance(value, str) for value in bag.values())
    replicas = json.loads(bag["replicas"])
    assert replicas[0]["seeds"] == {"3.seed": 42}
    assert replicas[0]["outputs"][0]["decoded"] is True


def test_a_failure_adds_the_comfy_error_artifact_with_its_phase() -> None:
    failure = Failure(phase="runtime", message="CUDA out of memory", node_id="3")

    bag = evidence(out(decoded=False), failure=failure).to_artifacts()

    error = json.loads(bag["comfy_error"])
    assert error["phase"] == "runtime"
    assert error["node_id"] == "3"
    assert "out of memory" in error["message"]


def test_evidence_round_trips_through_the_bag_and_stdout() -> None:
    original = evidence(out(), failure=None, logs="a\nb")

    restored = RunEvidence.from_artifacts(original.to_artifacts(), "a\nb")

    assert restored == original


def test_absent_logs_stay_distinct_from_empty_logs() -> None:
    for logs in (None, ""):
        run = evidence(out(), logs=logs)
        assert RunEvidence.from_artifacts(run.to_artifacts(), logs).logs == logs


def test_a_bag_missing_the_run_or_replicas_is_an_internal_error_not_a_guess() -> None:
    bag = evidence(out()).to_artifacts()
    for missing in ("run", "replicas"):
        broken = {k: v for k, v in bag.items() if k != missing}
        with pytest.raises(ComfyOptError) as raised:
            RunEvidence.from_artifacts(broken, None)
        assert raised.value.code == "internal_error"


def test_the_new_fields_default_to_none_and_the_new_evidence_round_trips_through_the_bag() -> None:
    plain = evidence(out())
    assert plain.seed_strategy is None
    assert plain.seed_detection is None
    assert plain.replicas[0].graph_sha256 is None
    assert plain.replicas[0].failure is None

    fault = Failure(phase="runtime", message="boom", node_id="3")
    replica = ReplicaEvidence(
        index=0, seeds={"3.seed": 1}, outputs=(out(),), graph_sha256="h" * 64, failure=fault
    )
    original = plain.model_copy(
        update={
            "replicas": (replica,),
            "seed_strategy": SeedStrategy(label="clamped_for_isolation", source="surface"),
            "seed_detection": "names_only",
        }
    )

    restored = RunEvidence.from_artifacts(original.to_artifacts(), original.logs)

    assert restored == original
