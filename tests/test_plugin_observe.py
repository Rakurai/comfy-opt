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


def test_an_empty_question_list_returns_no_answers_and_opens_no_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("an image was opened")

    monkeypatch.setattr(Image, "open", refuse)

    assert observe(tmp_path, []) == []


def test_the_realized_count_is_the_reported_number_not_the_listed_samples(tmp_path: Path) -> None:
    asked = [question("realized_count", "integer", "execution")]

    [answer] = observe(tmp_path / "listed", asked)

    assert (answer.availability, answer.value) == ("available", 1)
    assert answer.subject.model_dump() == {
        "execution_id": "r1",
        "sample_id": None,
        "output_id": None,
    }

    # Zero realized is a value, not an absence, and keeps its integer type.
    document = fixture_document()
    document["result"].update({"realized": 0, "samples": [], "outputs": [], "failures": []})
    [none_realized] = observe(tmp_path / "zero", asked, {}, document)

    assert (none_realized.availability, none_realized.value) == ("available", 0)
    assert type(none_realized.value) is int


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


def test_provenance_names_plugin_revision_measurement_and_the_samples_reported_settings(
    tmp_path: Path,
) -> None:
    """Two realized samples with their own outputs and seeds: an answer that borrowed the first
    sample's seed would pass with one sample alone."""
    document = fixture_document()
    result = document["result"]
    result.update(realized=2, failures=[])
    result["outputs"][1]["sample_id"] = "s2"
    files = {"portrait.png": png_bytes(8, 4), "mask.png": png_bytes(3, 2)}

    found = answers_by_subject(observe(tmp_path, [question("width", "integer")], files, document))

    identity = make_plugin().describe().identity
    assert len(found) == 2
    for sample_id, output_id, seed, width in (("s1", "image", 811, 8), ("s2", "mask", 812, 3)):
        answer = found[("width-output", sample_id, output_id)]
        assert answer.value == width
        assert answer.provenance.model_dump() == {
            "plugin": identity.plugin,
            "revision": identity.revision,
            "measurement": "width",
            "settings": {"sample": {"seed": seed}},
        }


@pytest.mark.parametrize(
    ("measurement", "expected", "image"),
    [
        ("sharpness", 20 / 9, white_centre_png()),
        ("luminance_mean", 1 / 25, white_centre_png()),
        ("luminance_spread", (1 / 25 - (1 / 25) ** 2) ** 0.5, white_centre_png()),
        ("clipped_dark_fraction", 24 / 25, white_centre_png()),
        ("clipped_bright_fraction", 1 / 25, white_centre_png()),
        ("clipped_bright_fraction", 0.0, png_bytes(6, 4, grey=0)),
    ],
    ids=["sharpness", "mean", "spread", "dark", "bright", "zero-is-a-value"],
)
def test_an_image_measure_has_the_hand_worked_value_with_its_metrics_version(
    tmp_path: Path, measurement: str, expected: float, image: bytes
) -> None:
    # Interior pixels of the 5x5 image are the 3x3 block round the centre. The Laplacian is -4
    # at the white centre, +1 at its four neighbours and 0 at the corners: mean 0, population
    # variance (16 + 4) / 9. A Laplacian clipped at zero, as an 8-bit filter gives, differs.
    # The all-black image scores exactly zero bright pixels, which must stay a float value.
    files = {"portrait.png": image}

    answers = observe(tmp_path, [question(measurement, "float")], files)

    found = answers_by_subject(answers)[(f"{measurement}-output", "s1", "image")]
    assert found.availability == "available"
    assert type(found.value) is float
    assert found.value == pytest.approx(expected, abs=APPROX)
    assert found.provenance.measurement == measurement
    assert found.provenance.settings == {"metrics": "metrics-1", **SAMPLE_1}
