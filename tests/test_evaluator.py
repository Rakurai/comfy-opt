"""R5, R6, R7: the plugin evaluator scores comparable evidence and writes the manifest.

Expected numbers are worked by hand from the goal's weights (3, 1, 1 normalize to 0.6, 0.2,
0.2) and a scripted scorer, not read back from the stub. The stub itself is pinned separately.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from comfy_opt.core.run_files import MANIFEST_FILE, RunDirectory
from comfy_opt.core.run_record import (
    EVALUATOR_FAILED,
    Failure,
    ReferenceRecord,
    ResultsManifest,
    SourceRun,
)
from comfy_opt.evaluator import StubCritic, evaluate_run
from tests.support.checks import fresh_target, write_goal
from tests.support.evidence import DECODED, MISSING, UNDECODED, build_run
from tests.support.goals import axis
from tests.support.scoring import ScriptedScorer

pytestmark = pytest.mark.usefixtures("isolated_git")

AXES = ("adherence", "realism", "composition")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 3), axis("realism", 1), axis("composition", 1)])
    return target


def manifest_on_disk(run: RunDirectory) -> ResultsManifest:
    return ResultsManifest.model_validate_json((run.path / MANIFEST_FILE).read_text())


def test_the_stub_scores_every_declared_axis_and_claims_no_assessment(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(tmp_path / "root")

    result = evaluate_run(target, evidence, StubCritic())

    assert result.aggregate_metrics == {
        "adherence": 0.0,
        "realism": 0.0,
        "composition": 0.0,
        "weighted_blend": 0.0,
        "weighted_blend_std": 0.0,
    }
    [output] = result.manifest.replicas[0].outputs
    assert output.status == "scored"
    assert output.scores == {"adherence": 0.0, "realism": 0.0, "composition": 0.0}
    assert result.manifest.evaluator.version == "pipeline-1"
    assert result.manifest.evaluator.kind == "stub"
    assert manifest_on_disk(run) == result.manifest


def test_aggregates_are_per_axis_medians_and_the_median_and_spread_of_the_output_blends(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root", (("9", DECODED), ("20", DECODED)))
    scorer = ScriptedScorer(
        {"adherence": 0.8, "realism": 0.4, "composition": 0.2},
        {"adherence": 0.2, "realism": 0.4, "composition": 0.6},
    )

    result = evaluate_run(target, evidence, scorer)

    assert result.aggregate_metrics == pytest.approx(
        {
            "adherence": 0.5,
            "realism": 0.4,
            "composition": 0.4,
            "weighted_blend": 0.46,
            "weighted_blend_std": 0.14,
        }
    )
    scores = [o.scores for o in result.manifest.replicas[0].outputs]
    assert scores == [
        {"adherence": 0.8, "realism": 0.4, "composition": 0.2},
        {"adherence": 0.2, "realism": 0.4, "composition": 0.6},
    ]


def test_each_output_has_a_stable_identity_and_its_retained_file(
    target: Path, tmp_path: Path
) -> None:
    refs = (
        ReferenceRecord(
            slot="ref", node_id="10", image="input/ref.png", sha256="c" * 64, uploaded_as="s.png"
        ),
    )
    evidence, _ = build_run(tmp_path / "root", references=refs, seeds={"3.seed": 42})

    manifest = evaluate_run(target, evidence, StubCritic()).manifest

    [output] = manifest.replicas[0].outputs
    assert output.identity.model_dump() == {
        "run_id": "r1",
        "replica_index": 0,
        "node_id": "9",
        "output_index": 0,
    }
    assert output.file == "outputs/replica-0/9-0/out.png"
    assert manifest.replicas[0].seeds == {"3.seed": 42}
    assert manifest.references == refs
    assert manifest.graph_sha256 == "g" * 64
    assert manifest.layout_version == 1


def test_an_output_with_a_supplied_rendered_identity_keeps_it_and_carries_the_source_run(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root", slots=(("9", DECODED), ("10", DECODED)))
    [replica] = evidence.replicas
    first, second = replica.outputs
    source = SourceRun(run_id="render-1", path="evaluations/render-1", graph_sha256="a" * 64)
    rendered = first.model_copy(update={"rendered_run_id": "render-1"})
    evidence = evidence.model_copy(
        update={
            "source_run": source,
            "replicas": (replica.model_copy(update={"outputs": (rendered, second)}),),
        }
    )

    manifest = evaluate_run(target, evidence, StubCritic()).manifest

    identities = [o.identity.run_id for o in manifest.replicas[0].outputs]
    assert identities == ["render-1", "r1"]
    assert manifest.run_id == "r1"
    assert manifest.source_run == source


def test_a_scored_run_ends_complete_and_its_manifest_is_there_first(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evidence, run = build_run(tmp_path / "root")
    manifest_when_status_written: list[bool] = []
    real = RunDirectory.write_status

    def spy(self: RunDirectory, state: str, failure: Failure | None = None) -> object:
        manifest_when_status_written.append((self.path / MANIFEST_FILE).exists())
        return real(self, state, failure)  # type: ignore[arg-type]

    monkeypatch.setattr(RunDirectory, "write_status", spy)

    result = evaluate_run(target, evidence, StubCritic())

    assert run.read_status().state == "complete"
    assert result.manifest.state == "complete"
    assert manifest_when_status_written == [True]


@pytest.mark.parametrize(
    "failure",
    [
        Failure(phase="submit", code="comfy_rejected", message="ComfyUI rejected the graph"),
        Failure(phase="runtime", message="out of memory", node_id="3"),
    ],
)
def test_a_failed_run_has_no_scores_a_failed_manifest_and_a_failed_status(
    target: Path, tmp_path: Path, failure: Failure
) -> None:
    evidence, run = build_run(tmp_path / "root", (("9", MISSING),), failure=failure)

    result = evaluate_run(target, evidence, StubCritic())

    assert result.aggregate_metrics == {}
    assert result.manifest.state == "failed"
    assert result.manifest.failure is not None
    assert result.manifest.failure.phase == failure.phase
    [output] = result.manifest.replicas[0].outputs
    assert (output.status, output.scores, output.file) == ("missing", None, None)
    assert run.read_status().state == "failed"
    assert result.details["failure"]["phase"] == failure.phase
    assert result.details["failure"]["message"] == failure.message


def test_a_failed_run_never_calls_the_scorer(target: Path, tmp_path: Path) -> None:
    failure = Failure(phase="decode", message="truncated")
    evidence, _ = build_run(tmp_path / "root", (("9", UNDECODED),), failure=failure)
    scorer = ScriptedScorer()

    evaluate_run(target, evidence, scorer)

    assert scorer.seen == []


def test_an_undecodable_output_among_decoded_ones_is_a_render_failure_and_the_rest_score(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root", (("9", DECODED), ("20", UNDECODED), ("21", MISSING)))
    scorer = ScriptedScorer({"adherence": 0.5, "realism": 0.5, "composition": 0.5})

    result = evaluate_run(target, evidence, scorer)

    statuses = [o.status for o in result.manifest.replicas[0].outputs]
    assert statuses == ["scored", "render_failed", "missing"]
    assert len(scorer.seen) == 1
    assert result.aggregate_metrics["weighted_blend"] == pytest.approx(0.5)
    assert result.manifest.state == "complete"


def test_an_evaluator_failure_on_an_image_is_told_from_a_scored_output(
    target: Path, tmp_path: Path
) -> None:
    evidence, _ = build_run(tmp_path / "root", (("9", DECODED), ("20", DECODED)))
    scorer = ScriptedScorer(None, {"adherence": 0.4, "realism": 0.4, "composition": 0.4})

    result = evaluate_run(target, evidence, scorer)

    outputs = result.manifest.replicas[0].outputs
    assert [o.status for o in outputs] == ["evaluator_failed_with_image", "scored"]
    assert outputs[0].scores is None
    assert outputs[0].file is not None
    assert result.manifest.state == "complete"


def test_an_evaluator_failure_with_no_image_to_read_is_told_from_one_with_it(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(tmp_path / "root", (("9", DECODED),))
    (run.path / "outputs" / "replica-0" / "9-0" / "out.png").unlink()
    scorer = ScriptedScorer()

    result = evaluate_run(target, evidence, scorer)

    [output] = result.manifest.replicas[0].outputs
    assert output.status == "evaluator_failed_without_image"
    assert scorer.seen == []


def test_when_no_output_could_be_scored_the_run_is_failed_with_the_evaluator_as_the_cause(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(tmp_path / "root", (("9", DECODED),))

    result = evaluate_run(target, evidence, ScriptedScorer(None))

    assert result.aggregate_metrics == {}
    assert result.manifest.state == "failed"
    assert result.manifest.failure is not None
    assert (result.manifest.failure.phase, result.manifest.failure.code) == (
        None,
        EVALUATOR_FAILED,
    )
    assert run.read_status().state == "failed"


def test_free_text_lives_only_under_prose(target: Path, tmp_path: Path) -> None:
    failure = Failure(phase="runtime", message="THE-FAILURE-TEXT", node_id="3")
    evidence, _ = build_run(
        tmp_path / "root", (("9", UNDECODED),), failure=failure
    )

    manifest = evaluate_run(target, evidence, StubCritic()).manifest

    document = json.loads(manifest.model_dump_json())
    prose = document.pop("prose")
    assert "THE-FAILURE-TEXT" in json.dumps(prose)
    assert "image file is truncated" in json.dumps(prose)
    assert "THE-FAILURE-TEXT" not in json.dumps(document)
    assert "image file is truncated" not in json.dumps(document)


def test_the_result_names_the_run_for_a_consumer_that_minted_nothing(
    target: Path, tmp_path: Path
) -> None:
    evidence, run = build_run(tmp_path / "root")

    result = evaluate_run(target, evidence, StubCritic())

    assert result.details["run_id"] == "r1"
    assert result.details["run_dir"] == str(run.path)
    assert (result.details["evaluator"]["version"], result.details["evaluator"]["kind"]) == (
        "pipeline-1",
        "stub",
    )
    json.dumps(result.details)


def test_axes_whose_descriptions_the_sidecar_holds_are_read_from_the_chains_checkout(
    tmp_path: Path,
) -> None:
    from comfy_opt.core.errors import ComfyOptError
    from tests.support.checks import write_sidecar

    checkout = fresh_target(tmp_path)
    write_goal(
        checkout,
        axes=[{"name": "adherence", "weight": 1}, {"name": "realism", "weight": 1}],
    )
    write_sidecar(
        checkout, axis_descriptions={"adherence": "hidden one", "realism": "hidden two"}
    )
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / "goal.yaml").write_bytes((checkout / "goal.yaml").read_bytes())
    evidence, _ = build_run(tmp_path / "root")

    with pytest.raises(ComfyOptError):
        evaluate_run(worktree, evidence, StubCritic())
    result = evaluate_run(worktree, evidence, StubCritic(), trusted_dir=checkout)

    assert result.aggregate_metrics == {
        "adherence": 0.0,
        "realism": 0.0,
        "weighted_blend": 0.0,
        "weighted_blend_std": 0.0,
    }
