"""R4 of slice 229: `sample_seed` is a declared measurement that observe answers per sample.

The measurement's ID, scope (sample) and answer type (integer) are those of the specification
section "Sampling settled in slice 229". Results are built by hand so the answers are checked
against known seeds, and one test goes through `execute` for the whole path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import (
    EvidenceReference,
    ExecutionResult,
    OutputRecord,
    Question,
    SampleRecord,
)

from tests.support.plugin import (
    execution_request,
    make_plugin,
    observation_request,
    workflow_project,
)
from tests.support.run_source import FakeRunSource

UINT64_MAX = 2**64 - 1


def seed_question(
    scope: str = "sample", answer_type: str = "integer", qid: str = "q-seed", **fields: Any
) -> Question:
    return Question.model_validate(
        {
            "question_id": qid,
            "text": "the seed of the sample",
            "answer_type": answer_type,
            "source": "run",
            "subject_scope": scope,
            "measurement": "sample_seed",
            **fields,
        }
    )


def observe_samples(
    tmp_path: Path,
    samples: list[SampleRecord],
    questions: list[Question],
    outputs: list[OutputRecord] | None = None,
) -> list[Any]:
    project = workflow_project(tmp_path)
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    request = execution_request(project, evidence_dir, count=len(samples))
    result = ExecutionResult(samples=samples, outputs=outputs or [])
    return list(make_plugin().observe(observation_request(request, result, questions)))


def output_of(sample_id: str) -> OutputRecord:
    """An output record whose file is absent: a scope mismatch needs no file to be unavailable."""
    reference = EvidenceReference(
        path=f"{sample_id}/9-0.png", media_type="image/png", digest="sha256:" + "0" * 64
    )
    return OutputRecord(
        output_id="9-0", sample_id=sample_id, media_type="image/png", evidence=reference
    )


def sample(index: int, **realized: Any) -> SampleRecord:
    return SampleRecord(sample_id=f"sample-{index}", index=index, realized_inputs=realized)


def test_describe_declares_the_seed_measurement_once() -> None:
    declared = [m.measurement_id for m in make_plugin().describe().measurements]

    assert declared.count("sample_seed") == 1


def test_each_sample_answers_with_the_seed_it_realized(tmp_path: Path) -> None:
    samples = [sample(1, **{"3.seed": 156680208700286}), sample(2, **{"3.seed": UINT64_MAX})]

    answers = observe_samples(tmp_path, samples, [seed_question()])

    assert [(a.subject.sample_id, a.subject.output_id) for a in answers] == [
        ("sample-1", None),
        ("sample-2", None),
    ]
    assert [(a.availability, a.value) for a in answers] == [
        ("available", 156680208700286),
        ("available", UINT64_MAX),
    ]
    for answer in answers:
        assert answer.reason is None
        assert answer.output is None
        assert answer.question_id == "q-seed"
        assert answer.provenance.measurement == "sample_seed"
        assert answer.provenance.evidence == []
        assert answer.provenance.settings == {}


def test_a_sample_with_no_realized_seed_is_unavailable_never_defaulted(tmp_path: Path) -> None:
    [answer] = observe_samples(tmp_path, [sample(1)], [seed_question()])

    assert (answer.availability, answer.value) == ("unavailable", None)
    assert answer.reason
    assert answer.provenance.measurement == "sample_seed"


def test_a_sample_with_several_realized_seeds_is_unavailable_never_chosen_from(
    tmp_path: Path,
) -> None:
    several = sample(1, **{"3.seed": 5, "4.noise_seed": 9})

    [answer] = observe_samples(tmp_path, [several], [seed_question()])

    assert (answer.availability, answer.value) == ("unavailable", None)
    assert answer.reason


@pytest.mark.parametrize(
    "asked",
    [
        seed_question(scope="execution"),
        seed_question(scope="output"),
        seed_question(answer_type="float"),
        seed_question(answer_type="text"),
    ],
)
def test_a_seed_question_with_another_scope_or_type_is_unavailable(
    tmp_path: Path, asked: Question
) -> None:
    answers = observe_samples(
        tmp_path, [sample(1, **{"3.seed": 7})], [asked], outputs=[output_of("sample-1")]
    )

    assert answers
    assert {(a.availability, a.value) for a in answers} == {("unavailable", None)}
    assert all(a.reason for a in answers)


def test_a_seed_outside_the_questions_bounds_is_unavailable(tmp_path: Path) -> None:
    asked = seed_question(bounds={"min": 0, "max": 100})

    answers = observe_samples(
        tmp_path, [sample(1, **{"3.seed": 7}), sample(2, **{"3.seed": 700})], [asked]
    )

    assert [(a.availability, a.value) for a in answers] == [
        ("available", 7),
        ("unavailable", None),
    ]


def test_the_seeds_executed_samples_report_are_the_seeds_observe_answers(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    request = execution_request(project, tmp_path / "evidence", count=3)
    plugin = make_plugin(FakeRunSource())
    result = plugin.execute(request)

    answers = list(plugin.observe(observation_request(request, result, [seed_question()])))

    assert [a.value for a in answers] == [s.realized_inputs["3.seed"] for s in result.samples]
    assert [a.subject.sample_id for a in answers] == ["sample-1", "sample-2", "sample-3"]
    assert {a.availability for a in answers} == {"available"}
