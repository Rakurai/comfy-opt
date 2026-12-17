"""E14: the optimus-independent mapping of a results manifest into an evaluation result.

`comfy_opt.core.result_mapping.map_evaluation(manifest, evidence_ref)` returns a frozen model of
exactly four fields: `aggregate_metrics` (the manifest's axis medians, `weighted_blend` and
`weighted_blend_std`, and no check counts), `constraints` (each check's aggregate status under its
name, in goal order), `evidence_ref` (the reference it was given) and `evaluator_version` (the
manifest's evaluator version). It reads only the manifest's numeric part. Imports of the function
are deferred so a missing module fails these tests and not collection.
"""

from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.run_record import AnalystSkipped, ResultsManifest
from comfy_opt.evaluator import evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.critics import CRITIC_TEXTS, Judged, ScriptedCritic, Unavailable
from tests.support.evidence import DECODED, MISSING, build_replicas
from tests.support.goals import axis

pytestmark = pytest.mark.usefixtures("isolated_git")

FIXTURES = Path(__file__).parent / "fixtures" / "run_written_by_main"
SCORES = {"adherence": 0.8, "realism": 0.4}
FAULT_TEXT = "THE-FAULT-TEXT-5e2b"


def mapped(manifest: ResultsManifest, evidence_ref: str = "evaluations/r1") -> Any:
    return import_module("comfy_opt.core.result_mapping").map_evaluation(manifest, evidence_ref)


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 3), axis("realism", 1)],
        required_elements=["apple", "red table"],
        forbidden_elements=["text"],
    )
    return target


def mixed_manifest(target: Path, tmp_path: Path) -> ResultsManifest:
    """Three outputs: the apple check fails, the red table check is unverified on one output
    and the text check passes everywhere."""
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)] for _ in range(3)])
    replies = (
        Judged(SCORES, {"apple": "absent", "red table": "present", "text": "absent"}),
        Judged(SCORES, {"apple": "present", "red table": "not_judged", "text": "absent"}),
        Judged(SCORES, {"apple": "present", "red table": "present", "text": "absent"}),
    )
    return evaluate_run(target, evidence, ScriptedCritic(*replies)).manifest


def test_the_mapping_names_each_aggregate_each_check_status_the_reference_and_the_version(
    target: Path, tmp_path: Path
) -> None:
    manifest = mixed_manifest(target, tmp_path)

    result = mapped(manifest, "evaluations/consumer-3")

    assert result.aggregate_metrics == pytest.approx(
        {"adherence": 0.8, "realism": 0.4, "weighted_blend": 0.7, "weighted_blend_std": 0.0}
    )
    assert list(result.constraints.items()) == [
        ("required.apple", "failed"),
        ("required.red_table", "unverified"),
        ("forbidden.text", "passed"),
    ]
    assert result.evidence_ref == "evaluations/consumer-3"
    assert result.evaluator_version == "pipeline-1"


def test_the_mapping_holds_exactly_those_four_fields(target: Path, tmp_path: Path) -> None:
    result = mapped(mixed_manifest(target, tmp_path))

    assert set(json.loads(result.model_dump_json())) == {
        "aggregate_metrics",
        "constraints",
        "evidence_ref",
        "evaluator_version",
    }


def test_an_unjudged_run_maps_no_aggregates_and_every_check_unverified(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])
    skipped = AnalystSkipped(reason="analyst_not_configured")

    result = mapped(evaluate_run(target, evidence, skipped).manifest)

    assert result.aggregate_metrics == {}
    assert dict(result.constraints) == dict.fromkeys(
        ["required.apple", "required.red_table", "forbidden.text"], "unverified"
    )


def test_a_goal_without_checks_maps_no_constraints(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 1), axis("realism", 1)])
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)]])

    result = mapped(evaluate_run(target, evidence, ScriptedCritic(Judged(SCORES))).manifest)

    assert result.constraints == {}
    assert set(result.aggregate_metrics) == {
        "adherence",
        "realism",
        "weighted_blend",
        "weighted_blend_std",
    }


def test_a_manifest_written_by_main_maps_with_its_stub_version_and_no_constraints() -> None:
    manifest = ResultsManifest.model_validate_json((FIXTURES / "manifest.json").read_text())

    result = mapped(manifest, "evaluations/r1")

    assert result.aggregate_metrics == manifest.aggregates
    assert result.constraints == {}
    assert result.evaluator_version == "stub-1"


def test_no_prose_enters_the_mapping_and_the_prose_is_never_read(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_replicas(tmp_path / "root", [[("9", DECODED)], [("9", DECODED)]])
    critic = ScriptedCritic(Judged(SCORES), Unavailable(FAULT_TEXT))
    manifest = evaluate_run(target, evidence, critic).manifest
    assert FAULT_TEXT in json.dumps(manifest.prose)
    stripped = manifest.model_copy(update={"prose": {}})

    result = mapped(manifest)

    assert result == mapped(stripped)
    for text in (FAULT_TEXT, *CRITIC_TEXTS):
        assert text not in result.model_dump_json()


def test_replica_count_counts_replicas_once_not_their_output_slots(
    target: Path, tmp_path: Path
) -> None:
    """Two slots per replica: three scored outputs and three decoded ones sit in two replicas
    of three, so the counts differ from the output counts."""
    from comfy_opt.core.result_mapping import replica_count

    evidence, _ = build_replicas(
        tmp_path / "root",
        [
            [("9", DECODED), ("10", DECODED)],
            [("9", DECODED), ("10", MISSING)],
            [("9", MISSING), ("10", MISSING)],
        ],
    )
    critic = ScriptedCritic(*[Judged(SCORES) for _ in range(3)])

    manifest = evaluate_run(target, evidence, critic).manifest

    count = replica_count(manifest)
    assert (count.scored, count.decoded, count.total) == (2, 2, 3)
    assert sum(o.status == "scored" for r in manifest.replicas for o in r.outputs) == 3
    assert sum(len(r.outputs) for r in manifest.replicas) == 6
