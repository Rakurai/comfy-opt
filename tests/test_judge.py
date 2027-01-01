"""Observe catalog outputs independently, even with a missing reference."""

import asyncio
import threading
from pathlib import Path
from typing import Any

import pytest
from loam.adapter import AgentAssignment, Context, Evidence
from loam.models import Method, Question, Subject
from PIL import Image

from comfy_opt import observe as observe_module
from comfy_opt.adapter import ComfyOpt
from comfy_opt.observe import observe


class FakeFacility:
    model = "fake-judge"

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.assignments: list[AgentAssignment] = []

    async def commission(self, assignment: AgentAssignment) -> dict[str, Any]:
        self.assignments.append(assignment)
        return self.answers


class Recorder:
    def __init__(self) -> None:
        self.results: dict[str, dict[str, Any]] = {}

    async def answer(
        self, subject: Subject, question: str, result: dict[str, Any], method: Method
    ) -> None:
        self.results[question] = result


def _png(path: Path) -> Path:
    Image.new("RGB", (2, 2)).save(path)
    return path


def _judge(tmp_path: Path, facility: FakeFacility, questions: list[Question]) -> Recorder:
    subject = Subject(kind="output", id="o1")
    evidence = Evidence(subject, {}, [_png(tmp_path / "out.png")])
    ctx = Context({}, [], [], {}, None, asyncio.Event(), project_root=tmp_path, agents=facility)
    report = Recorder()
    asyncio.run(observe(ctx, questions, [evidence], report))
    return report


def test_reference_question_gets_labelled_images_and_missing_reference_only_loses_itself(
    tmp_path: Path,
) -> None:
    reference = _png(tmp_path / "ref.png")
    questions = [
        Question(id="red", text="Is the kite red?", scope="output", type="boolean", method="judge"),
        Question(
            id="pose",
            text="How closely does the pose match R1?",
            scope="output",
            type="number",
            method="judge",
            min=1,
            max=5,
            parameters={"reference": str(reference), "anchors": "1 = absent or tiny, 5 = exact"},
        ),
        Question(
            id="color",
            text="Which color?",
            scope="output",
            type="text",
            method="judge",
            choices=["blue", "red"],
        ),
        Question(
            id="words",
            text="What words are visible?",
            scope="output",
            type="text",
            method="judge",
        ),
        Question(
            id="gone",
            text="Same style as the reference?",
            scope="output",
            type="boolean",
            method="judge",
            parameters={"reference": str(tmp_path / "missing.png")},
        ),
    ]
    facility = FakeFacility({"q1": False, "q2": 1, "q3": "blue", "q4": ""})
    report = _judge(tmp_path, facility, questions)

    (assignment,) = facility.assignments
    assert [label for label, _ in assignment.images] == ["Image to judge", "Reference R1"]
    assert assignment.images[1][1] == reference
    assert assignment.tools == []
    assert assignment.files == []
    assert "Same style" not in assignment.instructions
    assert "1 = absent or tiny" in assignment.instructions
    assert assignment.result_schema["properties"]["q3"]["enum"] == ["blue", "red", None]
    assert report.results["red"] == {"value": False}
    assert report.results["pose"] == {"value": 1}
    assert report.results["color"] == {"value": "blue"}
    assert report.results["words"] == {"value": ""}
    assert "unavailable" in report.results["gone"]


def test_all_references_missing_asks_no_one(tmp_path: Path) -> None:
    question = Question(
        id="gone",
        scope="output",
        type="boolean",
        method="judge",
        parameters={"reference": str(tmp_path / "missing.png")},
    )
    facility = FakeFacility({})
    report = _judge(tmp_path, facility, [question])
    assert not facility.assignments
    assert "unavailable" in report.results["gone"]


def test_catalog_measurements_on_a_mask_and_its_run(tmp_path: Path) -> None:
    mask = tmp_path / "mask.png"
    image = Image.new("L", (2, 1))
    image.putpixel((1, 0), 255)
    image.save(mask)
    adapter = ComfyOpt()
    questions = [
        Question.model_validate(output)
        for method in adapter.describe()["methods"]
        for output in method["outputs"]
        if output["method"] == "measure"
    ]
    subjects = [
        Evidence(Subject(kind="output", id="mask"), {}, [mask]),
        Evidence(Subject(kind="run", id="run"), {"completed": 1}, []),
    ]
    report = Recorder()
    ctx = Context({}, [], [], {}, None, asyncio.Event(), project_root=tmp_path)
    asyncio.run(adapter.observe(ctx, questions, subjects, report))
    assert report.results == {
        "decodable": {"value": True},
        "width": {"value": 2},
        "height": {"value": 1},
        "aspect_ratio": {"value": 2},
        "mean_luminance": {"value": 0.5},
        "luminance_stddev": {"value": 0.5},
        "sharpness": {"value": 0},
        "completed": {"value": 1},
    }


def _measures(*names: str) -> list[Question]:
    return [
        Question(id=n, scope="output", type="number", method="measure", measurement=n)
        for n in names
    ]


def test_decoding_is_off_the_loop_once_per_subject_and_stops_between_subjects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow decode must not freeze the loop, repeat, or outlive a Stop request."""
    entered, release = threading.Event(), threading.Event()
    decoded: list[str] = []
    real = observe_module._load

    def slow(path: Path) -> Image.Image:
        decoded.append(path.name)
        entered.set()
        assert release.wait(2), "the decode blocked the event loop"
        return real(path)

    monkeypatch.setattr(observe_module, "_load", slow)
    first, second = _png(tmp_path / "a.png"), _png(tmp_path / "b.png")
    subjects = [Evidence(Subject(kind="output", id=f.stem), {}, [f]) for f in (first, second)]
    stop = asyncio.Event()
    ctx = Context({}, [], [], {}, None, stop, project_root=tmp_path)
    questions = _measures("width", "height", "mean_luminance")

    async def scenario() -> Recorder:
        report = Recorder()
        task = asyncio.create_task(observe(ctx, questions, subjects, report))
        assert await asyncio.to_thread(entered.wait, 2)
        assert not task.done() and not report.results
        stop.set()  # Stop arrives during the first subject
        release.set()
        await task
        return report

    report = asyncio.run(scenario())
    assert decoded == ["a.png"]
    assert list(report.results) == ["width", "height", "mean_luminance"]


def test_movie_skips_still_measurement_and_judge_even_with_a_poster(tmp_path: Path) -> None:
    facility = FakeFacility({})
    ctx = Context({}, [], [], {}, None, asyncio.Event(), project_root=tmp_path, agents=facility)
    subject = Evidence(
        Subject(kind="output", id="movie"),
        {"media_type": "video/mp4"},
        [_png(tmp_path / "poster.png")],
    )
    questions = [
        Question(id="ask", scope="output", type="boolean", method="judge"),
        Question(
            id="read", scope="output", type="boolean", method="measure", measurement="decodable"
        ),
    ]
    report = Recorder()
    asyncio.run(observe(ctx, questions, [subject], report))
    assert not facility.assignments and all(
        "unavailable" in report.results[q.id] for q in questions
    )
