"""R1 to R7 of slice 253: `observe` answers `run` questions from Optimus's published request.

The request is Optimus's `observation-request.json`: two samples (`s1` seed 811, `s2` seed 812,
the second failed), one realized, and two outputs of `s1` named `portrait.png` (`image`) and
`mask.png` (`mask`). Each test writes the files the report names under a temporary output
directory. Expected image values are worked by hand from the definitions (luminance scaled to
[0, 1], 4-neighbour Laplacian over the interior, population statistics, clipping at exactly 0
and 255), never read back from the implementation.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tests.support.observation import (
    answers_by_subject,
    fixture_document,
    observation_request,
    png_bytes,
    question,
    truncated_png,
    white_centre_png,
    write_outputs,
)
from tests.support.plugin import make_plugin

APPROX = 1e-9
IMAGE_MEASURES = {
    "sharpness": "float",
    "luminance_mean": "float",
    "luminance_spread": "float",
    "clipped_dark_fraction": "float",
    "clipped_bright_fraction": "float",
}
REPORT_AND_FILE_MEASURES = {
    "realized_count": ("integer", "execution"),
    "width": ("integer", "output"),
    "height": ("integer", "output"),
    "decoded": ("boolean", "output"),
    "sha256": ("text", "output"),
}
SAMPLE_1 = {"sample": {"seed": 811}}


def observe(
    tmp_path: Path,
    questions: list[dict[str, Any]],
    files: dict[str, bytes] | None = None,
    document: dict[str, Any] | None = None,
) -> list[Any]:
    """Observe the fixture with `questions`; by default `portrait.png` is 8x4 and whole."""
    output_dir = tmp_path / "outputs"
    write_outputs(output_dir, files if files is not None else {"portrait.png": png_bytes(8, 4)})
    raw = document if document is not None else fixture_document()
    raw["questions"] = questions
    return list(make_plugin().observe(observation_request(output_dir, raw)))


def test_the_fixture_questions_are_answered_for_each_output_with_their_subjects(
    tmp_path: Path,
) -> None:
    files = {"portrait.png": png_bytes(8, 4), "mask.png": png_bytes(3, 2)}

    answers = observe(tmp_path, fixture_document()["questions"], files)

    found = answers_by_subject(answers)
    assert set(found) == {("width", "s1", "image"), ("width", "s1", "mask")}
    assert {key: a.value for key, a in found.items()} == {
        ("width", "s1", "image"): 8,
        ("width", "s1", "mask"): 3,
    }
    assert {a.availability for a in answers} == {"available"}
    assert {a.source for a in answers} == {"run"}
    assert {a.subject.execution_id for a in answers} == {"r1"}


def test_a_readable_image_is_answered_and_its_corrupt_sibling_is_unavailable_with_a_reason(
    tmp_path: Path,
) -> None:
    files = {"portrait.png": png_bytes(8, 4), "mask.png": truncated_png()}

    found = answers_by_subject(observe(tmp_path, fixture_document()["questions"], files))

    readable, corrupt = found[("width", "s1", "image")], found[("width", "s1", "mask")]
    assert (readable.availability, readable.value, readable.reason) == ("available", 8, None)
    assert (corrupt.availability, corrupt.value) == ("unavailable", None)
    assert corrupt.reason


def test_a_corrupt_file_is_not_decoded_yet_still_has_a_digest(tmp_path: Path) -> None:
    broken = truncated_png()
    asks = [
        question("decoded", "boolean"),
        question("sha256", "text"),
        question("height", "integer"),
    ]

    found = answers_by_subject(observe(tmp_path, asks, {"mask.png": broken}))

    assert found[("decoded-output", "s1", "mask")].value is False
    assert found[("decoded-output", "s1", "mask")].availability == "available"
    assert found[("sha256-output", "s1", "mask")].value == (
        "sha256:" + hashlib.sha256(broken).hexdigest()
    )
    assert found[("height-output", "s1", "mask")].availability == "unavailable"


def test_a_file_the_report_names_but_the_directory_lacks_is_unavailable_never_false(
    tmp_path: Path,
) -> None:
    asks = [question("decoded", "boolean"), question("width", "integer")]

    answers = observe(tmp_path, asks, {})

    assert len(answers) == 4
    for answer in answers:
        assert (answer.availability, answer.value) == ("unavailable", None)
        assert answer.reason


def test_a_path_that_leaves_the_output_directory_is_not_measured(tmp_path: Path) -> None:
    (tmp_path / "outside.png").write_bytes(png_bytes(9, 9))
    document = fixture_document()
    document["result"]["outputs"][1]["path"] = "../outside.png"

    found = answers_by_subject(
        observe(
            tmp_path,
            [question("width", "integer")],
            {"portrait.png": png_bytes(8, 4)},
            document,
        )
    )

    assert found[("width-output", "s1", "image")].value == 8
    escaped = found[("width-output", "s1", "mask")]
    assert (escaped.availability, escaped.value) == ("unavailable", None)
    assert escaped.reason


def test_an_empty_question_list_returns_no_answers_and_opens_no_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("an image was opened")

    monkeypatch.setattr(Image, "open", refuse)

    assert observe(tmp_path, []) == []


def test_zero_and_false_are_values_with_their_types(tmp_path: Path) -> None:
    document = fixture_document()
    document["result"].update({"realized": 0, "samples": [], "outputs": [], "failures": []})
    asked = [question("realized_count", "integer", "execution")]

    [none_realized] = observe(tmp_path / "zero", asked, {}, document)
    broken = answers_by_subject(
        observe(tmp_path / "false", [question("decoded", "boolean")], {"mask.png": truncated_png()})
    )[("decoded-output", "s1", "mask")]

    assert (none_realized.availability, none_realized.value) == ("available", 0)
    assert type(none_realized.value) is int
    assert (broken.availability, broken.value) == ("available", False)


def test_the_realized_count_is_the_reported_number_not_the_listed_samples(tmp_path: Path) -> None:
    [answer] = observe(tmp_path, [question("realized_count", "integer", "execution")])

    assert (answer.availability, answer.value) == ("available", 1)
    assert answer.subject.model_dump() == {
        "execution_id": "r1",
        "sample_id": None,
        "output_id": None,
    }


def test_each_question_is_answered_once_per_applicable_subject_and_no_other(
    tmp_path: Path,
) -> None:
    asks = [
        question("realized_count", "integer", "execution", "run"),
        question("realized_count", "integer", "sample", "per-sample"),
        question("width", "integer", question_id="per-output"),
    ]
    files = {"portrait.png": png_bytes(8, 4), "mask.png": png_bytes(3, 2)}

    answers = observe(tmp_path, asks, files)

    assert set(answers_by_subject(answers)) == {
        ("run", None, None),
        ("per-sample", "s1", None),
        ("per-sample", "s2", None),
        ("per-output", "s1", "image"),
        ("per-output", "s1", "mask"),
    }


def test_a_measurement_asked_at_a_scope_it_does_not_answer_is_unavailable_for_each_subject(
    tmp_path: Path,
) -> None:
    asked = [question("realized_count", "integer", "sample")]

    found = answers_by_subject(observe(tmp_path, asked))

    assert {key[1] for key in found} == {"s1", "s2"}
    for answer in found.values():
        assert (answer.availability, answer.value) == ("unavailable", None)
        assert answer.reason


@pytest.mark.parametrize(
    "asked",
    [
        question(None, "integer"),
        question("brightness", "integer"),
        question("sample_seed", "integer", "sample"),
        question("width", "float"),
        question("decoded", "integer"),
    ],
    ids=["no-measurement", "unknown", "seed-not-declared", "float-for-integer", "int-for-boolean"],
)
def test_a_question_the_plugin_cannot_answer_is_unavailable_never_defaulted(
    tmp_path: Path, asked: dict[str, Any]
) -> None:
    answers = observe(tmp_path, [asked])

    assert answers
    for answer in answers:
        assert (answer.availability, answer.value) == ("unavailable", None)
        assert answer.reason


def test_a_value_outside_the_declared_bounds_or_choices_is_unavailable(tmp_path: Path) -> None:
    asks = [
        question("width", "integer", question_id="within", bounds={"min": 0, "max": 8}),
        question("width", "integer", question_id="above", bounds={"max": 5}),
        question("width", "integer", question_id="listed", allowed_values=[5, 8]),
        question("width", "integer", question_id="unlisted", allowed_values=[9]),
    ]

    answers = observe(tmp_path, asks, {"portrait.png": png_bytes(8, 4)})

    status = {a.question_id: a.availability for a in answers if a.subject.output_id == "image"}
    assert status == {
        "within": "available",
        "above": "unavailable",
        "listed": "available",
        "unlisted": "unavailable",
    }
    assert all(a.reason for a in answers if a.availability == "unavailable")


def test_the_digest_is_the_hash_of_the_files_bytes(tmp_path: Path) -> None:
    data = png_bytes(8, 4)

    answers = observe(tmp_path, [question("sha256", "text")], {"portrait.png": data})

    image = answers_by_subject(answers)[("sha256-output", "s1", "image")]
    assert image.value == "sha256:" + hashlib.sha256(data).hexdigest()


def test_provenance_names_plugin_revision_measurement_and_the_samples_reported_settings(
    tmp_path: Path,
) -> None:
    asks = [
        question("width", "integer"),
        question("realized_count", "integer", "execution"),
        question("brightness", "float", question_id="unknown"),
    ]

    found = answers_by_subject(observe(tmp_path, asks))

    identity = make_plugin().describe().identity
    width = found[("width-output", "s1", "image")]
    assert width.provenance.model_dump() == {
        "plugin": identity.plugin,
        "revision": identity.revision,
        "measurement": "width",
        "settings": SAMPLE_1,
    }
    execution = found[("realized_count-execution", None, None)]
    assert execution.provenance.measurement == "realized_count"
    assert execution.provenance.settings == {}
    unknown = found[("unknown", "s1", "image")]
    assert unknown.provenance.measurement is None
    assert (unknown.provenance.plugin, unknown.provenance.revision) == (
        identity.plugin,
        identity.revision,
    )


def test_description_declares_exactly_the_measurements_observe_can_answer() -> None:
    declared = make_plugin().describe().measurements

    assert sorted(m.measurement_id for m in declared) == sorted(
        [*REPORT_AND_FILE_MEASURES, *IMAGE_MEASURES]
    )
    assert all(m.label.strip() for m in declared)


def test_every_declared_measurement_is_answered_for_a_decodable_output(tmp_path: Path) -> None:
    types = {**REPORT_AND_FILE_MEASURES, **{m: (t, "output") for m, t in IMAGE_MEASURES.items()}}
    declared = [m.measurement_id for m in make_plugin().describe().measurements]
    asks = [
        question(measurement, types[measurement][0], types[measurement][1])
        for measurement in declared
    ]

    answers = observe(tmp_path, asks, {"portrait.png": png_bytes(8, 4, grey=90)})

    assert declared
    assert len([a for a in answers if a.subject.output_id != "mask"]) == len(declared)
    for answer in answers:
        if answer.subject.output_id != "mask":
            assert answer.availability == "available", answer.reason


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
def test_an_image_measure_has_the_hand_worked_value_with_its_metrics_version(
    tmp_path: Path, measurement: str, expected: float
) -> None:
    # Interior pixels of the 5x5 image are the 3x3 block round the centre. The Laplacian is -4
    # at the white centre, +1 at its four neighbours and 0 at the corners: mean 0, population
    # variance (16 + 4) / 9. A Laplacian clipped at zero, as an 8-bit filter gives, differs.
    files = {"portrait.png": white_centre_png()}

    answers = observe(tmp_path, [question(measurement, "float")], files)

    image = answers_by_subject(answers)[(f"{measurement}-output", "s1", "image")]
    assert image.availability == "available"
    assert type(image.value) is float
    assert image.value == pytest.approx(expected, abs=APPROX)
    assert image.provenance.measurement == measurement
    assert image.provenance.settings == {"metrics": "metrics-1", **SAMPLE_1}


def test_a_measure_of_zero_is_a_value(tmp_path: Path) -> None:
    black = png_bytes(6, 4, grey=0)

    asked = [question("clipped_bright_fraction", "float")]

    answers = observe(tmp_path, asked, {"portrait.png": black})

    image = answers_by_subject(answers)[("clipped_bright_fraction-output", "s1", "image")]
    assert (image.availability, image.value) == ("available", 0.0)
    assert type(image.value) is float


def test_a_corrupt_image_loses_only_its_own_image_measures(tmp_path: Path) -> None:
    files = {"portrait.png": png_bytes(8, 4, grey=90), "mask.png": truncated_png()}

    found = answers_by_subject(observe(tmp_path, [question("sharpness", "float")], files))

    assert found[("sharpness-output", "s1", "image")].availability == "available"
    corrupt = found[("sharpness-output", "s1", "mask")]
    assert (corrupt.availability, corrupt.value) == ("unavailable", None)
    assert corrupt.reason
