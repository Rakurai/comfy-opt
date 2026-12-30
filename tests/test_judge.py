"""Observe catalog outputs independently, even with a missing reference."""

import asyncio
from pathlib import Path
from typing import Any

from loam.adapter import AgentAssignment, Context, Evidence
from loam.models import Method, Question, Subject
from PIL import Image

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
    ctx = Context({}, [], [], {}, None, asyncio.Event(), agents=facility)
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
    ctx = Context({}, [], [], {}, None, asyncio.Event())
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
