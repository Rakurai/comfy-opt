"""R1 to R4: observe answers `run` questions with availability and provenance.

Expected image values are worked by hand from the definitions in `docs/model.md` (luminance
scaled to [0, 1], 4-neighbour Laplacian over the interior, population statistics, clipping at
exactly 0 and 255), never read back from the implementation. The measurement IDs, scopes and
types are those of the specification section "Observe settled in slice 225".
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import Question
from PIL import Image

from comfy_opt.core.errors import ComfyOptError
from tests.support.plugin import (
    edit_workflow,
    execution_request,
    make_plugin,
    observation_request,
    workflow_project,
)
from tests.support.png import png_bytes, truncated_png
from tests.support.run_source import FakeRunSource

APPROX = 1e-9
SECOND_SAVE = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "b"}}
IMAGE_MEASURES = {
    "sharpness",
    "luminance_mean",
    "luminance_spread",
    "clipped_dark_fraction",
    "clipped_bright_fraction",
}
EXPECTED_MEASUREMENTS = IMAGE_MEASURES | {
    "sample_count",
    "output_width",
    "output_height",
    "output_decoded",
    "output_sha256",
    "sample_seed",
}


def white_pixel_png() -> bytes:
    """Five by five black with one white centre pixel."""
    image = Image.new("L", (5, 5), 0)
    image.putpixel((2, 2), 255)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def solid_png(value: int) -> bytes:
    return png_bytes(6, 4, (value, value, value))


def question(
    measurement: str | None,
    answer_type: str = "float",
    scope: str = "output",
    qid: str | None = None,
    **fields: Any,
) -> Question:
    return Question.model_validate(
        {
            "question_id": qid or f"q-{measurement}-{answer_type}-{scope}",
            "text": "observable property",
            "answer_type": answer_type,
            "source": "run",
            "subject_scope": scope,
            "measurement": measurement,
            **fields,
        }
    )


def observe(
    tmp_path: Path, questions: list[Question], files: dict[str, bytes] | None = None
) -> tuple[list[Any], Any, Any]:
    """Execute one sample saving `files` (node id to bytes, default one 8x4 PNG), then observe.

    Returns the observations, the execution result and the plugin."""
    files = files or {"9": png_bytes(8, 4)}
    project = workflow_project(tmp_path)
    edit_workflow(
        project,
        lambda w: w.update({node: SECOND_SAVE for node in files if node not in w}),
    )
    source = FakeRunSource(
        outputs={node: (f"file-{node}.png",) for node in files},
        file_bytes={f"file-{node}.png": data for node, data in files.items()},
    )
    plugin = make_plugin(source)
    request = execution_request(project, tmp_path / "evidence")
    result = plugin.execute(request)
    answers = list(plugin.observe(observation_request(request, result, questions)))
    return answers, result, plugin


def by_output(answers: list[Any]) -> dict[tuple[str, str], Any]:
    return {(a.question_id, a.subject.output_id): a for a in answers}


def test_description_declares_each_measurement_once_with_a_label() -> None:
    declared = make_plugin().describe().measurements

    assert sorted(m.measurement_id for m in declared) == sorted(EXPECTED_MEASUREMENTS)
    assert all(m.label.strip() for m in declared)


@pytest.mark.parametrize(
    ("measurement", "expected"),
    [
        ("sharpness", 20 / 9),
        ("luminance_mean", 1 / 25),
        ("luminance_spread", (1 / 25 - (1 / 25) ** 2) ** 0.5),
        ("clipped_dark_fraction", 24 / 25),
        ("clipped_bright_fraction", 1 / 25),
    ],
)
def test_an_image_measure_answers_each_decodable_output_with_the_hand_worked_value(
    tmp_path: Path, measurement: str, expected: float
) -> None:
    answers, result, _ = observe(tmp_path, [question(measurement)], {"9": white_pixel_png()})

    [answer] = answers
    assert answer.availability == "available"
    assert answer.value == pytest.approx(expected, abs=APPROX)
    assert isinstance(answer.value, float)
    assert answer.source == "run"
    assert answer.subject.output_id == "sample-1/9-0"
    assert answer.subject.sample_id == "sample-1"
    assert answer.output == result.outputs[0]


def test_the_same_image_gives_the_same_value_on_a_second_run(tmp_path: Path) -> None:
    ask = [question("sharpness")]

    first, _, _ = observe(tmp_path / "one", ask, {"9": white_pixel_png()})
    second, _, _ = observe(tmp_path / "two", ask, {"9": white_pixel_png()})

    assert first[0].value == second[0].value


def test_output_facts_answer_from_the_retained_file(tmp_path: Path) -> None:
    data = png_bytes(8, 4)
    asks = [
        question("output_width", "integer"),
        question("output_height", "integer"),
        question("output_decoded", "boolean"),
        question("output_sha256", "text"),
    ]

    answers, _, _ = observe(tmp_path, asks, {"9": data})

    values = {a.provenance.measurement: a.value for a in answers}
    assert values == {
        "output_width": 8,
        "output_height": 4,
        "output_decoded": True,
        "output_sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
    }
    assert all(a.availability == "available" for a in answers)


def test_zero_and_false_are_available_values_with_their_types(tmp_path: Path) -> None:
    asks = [question("clipped_bright_fraction"), question("output_decoded", "boolean")]

    answers, _, _ = observe(tmp_path / "zero", asks[:1], {"9": solid_png(0)})
    broken, _, _ = observe(tmp_path / "broken", asks[1:], {"9": truncated_png()})

    assert (answers[0].availability, answers[0].value) == ("available", 0.0)
    assert isinstance(answers[0].value, float)
    assert (broken[0].availability, broken[0].value) == ("available", False)
    assert isinstance(broken[0].value, bool)


def test_an_undecodable_output_is_unavailable_and_leaves_its_sibling_available(
    tmp_path: Path,
) -> None:
    asks = [question("sharpness"), question("output_sha256", "text")]
    files = {"9": png_bytes(8, 4), "10": truncated_png()}

    answers, _, _ = observe(tmp_path, asks, files)

    found = by_output(answers)
    good = found[("q-sharpness-float-output", "sample-1/9-0")]
    bad = found[("q-sharpness-float-output", "sample-1/10-0")]
    assert good.availability == "available"
    assert (bad.availability, bad.value) == ("unavailable", None)
    assert bad.reason
    assert found[("q-output_sha256-text-output", "sample-1/10-0")].availability == "available"


def test_a_file_removed_from_the_evidence_is_unavailable_with_a_reason(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    source = FakeRunSource(file_bytes={"ComfyUI_00001_.png": png_bytes(8, 4)})
    plugin = make_plugin(source)
    request = execution_request(project, tmp_path / "evidence")
    result = plugin.execute(request)
    (tmp_path / "evidence" / result.outputs[0].evidence.path).unlink()

    [answer] = plugin.observe(
        observation_request(request, result, [question("output_sha256", "text")])
    )

    assert (answer.availability, answer.value) == ("unavailable", None)
    assert answer.reason


def test_an_execution_question_is_answered_once_whatever_the_output_count(
    tmp_path: Path,
) -> None:
    files = {"9": png_bytes(8, 4), "10": png_bytes(4, 4)}

    asked = [question("sample_count", "integer", "execution")]

    answers, result, _ = observe(tmp_path, asked, files)

    [answer] = answers
    assert (answer.availability, answer.value) == ("available", 1)
    assert (answer.subject.execution_id, answer.subject.sample_id, answer.subject.output_id) == (
        "exec-1",
        None,
        None,
    )
    assert answer.output is None
    assert len(result.outputs) == 2


def test_a_sample_scope_question_is_unavailable_for_each_sample_with_a_reason(
    tmp_path: Path,
) -> None:
    answers, _, _ = observe(tmp_path, [question("sharpness", "float", "sample")])

    [answer] = answers
    assert (answer.availability, answer.value) == ("unavailable", None)
    assert answer.reason
    assert answer.subject.sample_id == "sample-1"
    assert answer.subject.output_id is None


@pytest.mark.parametrize(
    "asked",
    [
        question(None),
        question("brightness"),
        question("sample_count", "integer", "output"),
        question("sharpness", "integer"),
        question("output_width", "float"),
        question("output_decoded", "integer"),
    ],
    ids=["none", "unknown", "scope", "float-as-integer", "integer-as-float", "boolean-as-integer"],
)
def test_a_question_the_plugin_cannot_answer_is_unavailable_never_defaulted(
    tmp_path: Path, asked: Question
) -> None:
    answers, _, _ = observe(tmp_path, [asked])

    [answer] = answers
    assert (answer.availability, answer.value) == ("unavailable", None)
    assert answer.reason


def test_a_value_outside_the_declared_bounds_or_allowed_values_is_unavailable(
    tmp_path: Path,
) -> None:
    asks = [
        question("sharpness", qid="within", bounds={"min": 0, "max": 5}),
        question("sharpness", qid="above", bounds={"max": 1.0}),
        question("output_width", "integer", qid="listed", allowed_values=[5, 16]),
        question("output_width", "integer", qid="unlisted", allowed_values=[9]),
    ]

    answers, _, _ = observe(tmp_path, asks, {"9": white_pixel_png()})

    status = {a.question_id: a.availability for a in answers}
    assert status == {
        "within": "available",
        "above": "unavailable",
        "listed": "available",
        "unlisted": "unavailable",
    }
    assert all(a.reason for a in answers if a.availability == "unavailable")


def test_one_observation_per_question_and_subject_in_question_order(tmp_path: Path) -> None:
    asks = [
        question("sample_count", "integer", "execution", qid="a"),
        question("sharpness", qid="b"),
        question("output_decoded", "boolean", qid="c"),
    ]
    files = {"9": png_bytes(8, 4), "10": png_bytes(4, 4)}

    answers, _, _ = observe(tmp_path, asks, files)

    assert [(a.question_id, a.subject.output_id) for a in answers] == [
        ("a", None),
        ("b", "sample-1/9-0"),
        ("b", "sample-1/10-0"),
        ("c", "sample-1/9-0"),
        ("c", "sample-1/10-0"),
    ]


def test_every_declared_measurement_answers_a_decodable_output(tmp_path: Path) -> None:
    types = {"sample_count": "integer", "output_width": "integer", "output_height": "integer"}
    types |= {"output_decoded": "boolean", "output_sha256": "text"}
    types["sample_seed"] = "integer"
    scopes = {"sample_count": "execution", "sample_seed": "sample"}
    asks = [
        question(
            m.measurement_id,
            types.get(m.measurement_id, "float"),
            scopes.get(m.measurement_id, "output"),
        )
        for m in make_plugin().describe().measurements
    ]

    answers, _, _ = observe(tmp_path, asks)

    assert {a.availability for a in answers} == {"available"}


def test_provenance_names_the_plugin_revision_measurement_and_evidence_only(
    tmp_path: Path,
) -> None:
    asks = [
        question("sharpness", qid="image"),
        question("output_width", "integer", qid="fact"),
        question("sample_count", "integer", "execution", qid="execution"),
    ]

    answers, result, plugin = observe(tmp_path, asks)

    identity = plugin.describe().identity
    found = {a.question_id: a.provenance for a in answers}
    assert {p.plugin for p in found.values()} == {identity.plugin}
    assert {p.revision for p in found.values()} == {identity.revision}
    assert {k: p.measurement for k, p in found.items()} == {
        "image": "sharpness",
        "fact": "output_width",
        "execution": "sample_count",
    }
    assert found["image"].settings == {"metrics": "metrics-1"}
    assert found["fact"].settings == {}
    assert found["image"].evidence == [result.outputs[0].evidence]
    assert found["execution"].evidence == []
    assert "comfy.test" not in json.dumps([a.model_dump(mode="json") for a in answers])


def test_an_unanswerable_question_still_carries_provenance_without_a_measurement(
    tmp_path: Path,
) -> None:
    answers, _, plugin = observe(tmp_path, [question("brightness")])

    provenance = answers[0].provenance
    assert provenance.plugin == plugin.describe().identity.plugin
    assert provenance.measurement is None


def test_the_returned_observations_are_kept_beside_the_output_records(tmp_path: Path) -> None:
    answers, _, _ = observe(tmp_path, [question("sharpness")])

    document = json.loads((tmp_path / "evidence" / "observations.json").read_text())
    assert [o["output_id"] for o in document["outputs"]] == ["sample-1/9-0"]
    assert document["observations"] == [a.model_dump(mode="json") for a in answers]


def test_a_vlm_question_still_fails_loudly_and_writes_nothing(tmp_path: Path) -> None:
    vlm = question(None, "float", "output", qid="look", source="vlm")

    with pytest.raises(ComfyOptError) as refused:
        observe(tmp_path, [vlm])

    assert refused.value.code == "unsupported_rubric"
    assert not (tmp_path / "evidence" / "observations.json").exists()
