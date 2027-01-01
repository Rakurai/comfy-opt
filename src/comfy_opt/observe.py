"""Observe: deterministic image and run measurements, and grouped visual judgments (C6)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from loam.adapter import AgentAssignment, Context, Evidence, Object, ObserveReport
from loam.models import Method, Question, Subject, Value
from PIL import Image

from comfy_opt.observe_measures import (
    METRICS_VERSION,
    NotFinite,
    finite,
    luminance_stddev,
    mean_luminance,
    sharpness,
)


def _measure(
    name: str,
    text: str,
    kind: Literal["boolean", "integer", "number"],
    *,
    unit: str | None = None,
    minimum: float | None = None,
    maximum: float | None = None,
    scope: Literal["output", "run"] = "output",
) -> Object:
    return Question(
        id=name,
        text=text,
        scope=scope,
        type=kind,
        measurement=name,
        unit=unit,
        min=minimum,
        max=maximum,
    ).model_dump()


def _visual(
    name: str,
    description: str,
    kind: Literal["boolean", "number", "text"],
    *fields: Object,
) -> Object:
    return dict(
        name=name,
        description=description,
        scope="output",
        evidence="Output image and optional reference image",
        parameters=[
            dict(name="text", type="text", required=True),
            *fields,
            dict(name="reference", type="reference", required=False),
        ],
        outputs=[Question(id="answer", scope="output", type=kind, method="judge").model_dump()],
    )


METHODS: list[Object] = [
    dict(
        name="image_properties",
        description="Check whether a file decodes and measure its stored dimensions.",
        scope="output",
        evidence="Output file",
        parameters=[],
        outputs=[
            _measure("decodable", "File decodes as an image.", "boolean"),
            _measure("width", "Width in pixels.", "integer", unit="px", minimum=1),
            _measure("height", "Height in pixels.", "integer", unit="px", minimum=1),
            _measure("aspect_ratio", "Width divided by height.", "number", minimum=0),
        ],
    ),
    dict(
        name="image_statistics",
        description="Measure luminance and detail using Pillow L scaled to 0–1.",
        scope="output",
        evidence="Decoded image",
        parameters=[],
        outputs=[
            _measure("mean_luminance", "Mean luminance.", "number", minimum=0, maximum=1),
            _measure(
                "luminance_stddev",
                "Population standard deviation of luminance.",
                "number",
                minimum=0,
                maximum=0.5,
            ),
            _measure(
                "sharpness",
                "Variance of the four-neighbour Laplacian of luminance.",
                "number",
                minimum=0,
            ),
        ],
    ),
    dict(
        name="execution_statistics",
        description="Count completed samples in one run.",
        scope="run",
        evidence="Run record",
        parameters=[],
        outputs=[
            _measure(
                "completed",
                "Samples completed with a usable output.",
                "integer",
                unit="samples",
                minimum=0,
                scope="run",
            ),
        ],
    ),
    _visual("visual_predicate", "Test a visual statement.", "boolean"),
    _visual(
        "visual_classification",
        "Choose one named category.",
        "text",
        dict(name="choices", type="choices", required=True),
    ),
    _visual(
        "visual_rating",
        "Rate on an anchored numeric scale.",
        "number",
        dict(name="min", type="number", required=False, default=1),
        dict(name="max", type="number", required=False, default=5),
        dict(name="anchors", type="text", required=True),
    ),
    _visual("visual_description", "Give a short written answer.", "text"),
]

MEASUREMENTS = [q for method in METHODS for q in method["outputs"] if q["method"] == "measure"]

_JSON_TYPES = {"boolean": "boolean", "integer": "integer", "number": "number", "text": "string"}


class _Unreadable(Exception):
    """The file cannot be decoded as an image."""


def _load(path: Path) -> Image.Image:
    try:
        with Image.open(path) as opened:
            opened.load()
            return opened.copy()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        kind = type(error).__name__
        raise _Unreadable(f"{path.name} is not a decodable image ({kind})") from None


def _image_files(evidence: Evidence) -> list[Path]:
    return list(evidence.files)


def _completed(evidence: Evidence) -> int:
    facts = evidence.facts
    count = facts.get("completed")
    if isinstance(count, int) and not isinstance(count, bool):
        return count
    samples = facts.get("samples")
    if isinstance(samples, list):
        return sum(1 for s in samples if isinstance(s, dict) and s.get("outcome") == "completed")
    raise LookupError("the run reports neither a completed count nor sample outcomes")


def _method(question: Question) -> Method:
    if question.measurement == "completed":
        return Method(model=None, revision="run-facts-1", settings={})
    return Method(model=None, revision=METRICS_VERSION, settings={})


_IMAGE_MEASURES: dict[str, Callable[[Image.Image], Value]] = {
    "width": lambda image: image.width,
    "height": lambda image: image.height,
    "aspect_ratio": lambda image: image.width / image.height,
    "mean_luminance": mean_luminance,
    "luminance_stddev": luminance_stddev,
    "sharpness": lambda image: finite("sharpness", sharpness(image)),
}


def _measure_one(
    question: Question, evidence: Evidence, image: Image.Image | None, reason: str | None
) -> dict[str, Any]:
    name = question.measurement
    if name == "completed":
        if evidence.subject.kind != "run":
            return {"unavailable": "'completed' is measured on a run"}
        try:
            return {"value": _completed(evidence)}
        except LookupError as error:
            return {"unavailable": str(error)}
    if name == "decodable":
        return {"value": image is not None}
    compute = _IMAGE_MEASURES.get(name or "")
    if compute is None:
        return {"unavailable": f"the measurement {name!r} is not offered by this adapter"}
    if image is None:
        return {"unavailable": reason or "no image file was supplied"}
    try:
        return {"value": compute(image)}
    except NotFinite as error:
        return {"unavailable": str(error)}


def _judge_schema(questions: list[Question]) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for q in questions:
        schema: dict[str, Any] = {"type": [_JSON_TYPES[q.type], "null"]}
        if q.min is not None:
            schema["minimum"] = q.min
        if q.max is not None:
            schema["maximum"] = q.max
        if q.choices:
            schema["enum"] = [*q.choices, None]
        properties[q.id] = schema
    return {
        "type": "object",
        "properties": properties,
        "required": [q.id for q in questions],
        "additionalProperties": False,
    }


JUDGE_SYSTEM_PROMPT = (
    "You answer questions about one image. Judge only what is visible in it.\n"
    "Reference images show what a question compares against. Never score a reference.\n"
    "Use null when the image cannot settle the question. Do not guess from the likely prompt.\n"
    "Follow rating anchors, including an explicit score for an absent subject.\n"
    "Reply only with StructuredOutput."
)


def _reference(question: Question) -> Path | None:
    """The question's reference image; raise LookupError when named but unusable."""
    ref = question.parameters.get("reference")
    if ref is None:
        return None
    if not isinstance(ref, str) or not Path(ref).is_absolute() or not Path(ref).is_file():
        raise LookupError("the reference image is missing or unreadable")
    try:
        _load(Path(ref)).close()
    except _Unreadable:
        raise LookupError("the reference image is missing or unreadable") from None
    return Path(ref)


def _expectation(q: Question) -> str:
    if q.choices:
        return "one of " + json.dumps(q.choices)
    if q.type == "boolean":
        return "true/false"
    if q.min is not None and q.max is not None:
        return f"{q.min:g} to {q.max:g}"
    if q.min is not None:
        return f"at least {q.min:g}"
    if q.max is not None:
        return f"at most {q.max:g}"
    return q.type


def _judge_message(keyed: list[tuple[str, Question, str | None]]) -> str:
    lines = []
    for key, q, label in keyed:
        compare = f" Compare with {label}." if label else ""
        anchors = q.parameters.get("anchors")
        scale = f" Rating anchors: {anchors}." if anchors else ""
        lines.append(f"{key} ({_expectation(q)}): {q.text}{scale}{compare}")
    return "\n".join(lines)


def _typed(question: Question, value: object) -> Value | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value if question.type == "boolean" else None
    if isinstance(value, int):
        return value if question.type in ("integer", "number") else None
    if isinstance(value, float):
        return value if question.type == "number" else None
    if isinstance(value, str):
        return value if question.type == "text" else None
    return None


async def _judge(
    ctx: Context, evidence: Evidence, questions: list[Question], report: ObserveReport
) -> None:
    subject = evidence.subject
    agents = ctx.agents
    if agents is None:
        for q in questions:
            reason = "no judge is available for this assignment"
            await report.answer(subject, q.id, {"unavailable": reason}, Method())
        return
    method = Method()

    async def unavailable(q: Question, reason: str) -> None:
        await report.answer(subject, q.id, {"unavailable": reason}, method)

    subject_files = [p for p in _image_files(evidence) if p.is_file()]
    if not subject_files:
        for q in questions:
            await unavailable(q, "no image file is present to judge")
        return
    images = [("Image to judge", subject_files[0])]
    labels: dict[Path, str] = {}
    keyed: list[tuple[str, Question, str | None]] = []
    for q in questions:
        try:
            ref = await asyncio.to_thread(_reference, q)
        except LookupError as error:
            await unavailable(q, str(error))
            continue
        if ref is not None and ref not in labels:
            labels[ref] = f"R{len(labels) + 1}"
            images.append((f"Reference {labels[ref]}", ref))
        keyed.append((f"q{len(keyed) + 1}", q, labels[ref] if ref is not None else None))
    if not keyed:
        return
    try:
        result = await agents.commission(
            AgentAssignment(
                role="image-judge",
                instructions=_judge_message(keyed),
                files=[],
                tools=[],
                result_schema=_judge_schema([q.model_copy(update={"id": k}) for k, q, _ in keyed]),
                system_prompt=JUDGE_SYSTEM_PROMPT,
                images=images,
            )
        )
    except Exception as error:  # noqa: BLE001 - a failed judgment must not stop other subjects
        method = Method(model=agents.model, revision="visual-2")
        for _, q, _ in keyed:
            await unavailable(q, f"the judgment failed ({type(error).__name__})")
        return
    method = Method(model=agents.model, revision="visual-2")
    for key, q, _ in keyed:
        value = _typed(q, result.get(key))
        if value is None:
            await unavailable(q, "the judge gave no usable answer")
        else:
            await report.answer(subject, q.id, {"value": value}, method)


def _measure_all(evidence: Evidence, questions: list[Question]) -> list[dict[str, Any]]:
    """Decode the subject once and measure it. Blocking: run it off the event loop."""
    image: Image.Image | None = None
    reason: str | None = None
    if evidence.subject.kind != "run" and any(q.measurement != "completed" for q in questions):
        files = _image_files(evidence)
        if not files:
            reason = "no image file was supplied"
        else:
            try:
                image = _load(files[0])
            except _Unreadable as error:
                reason = str(error)
    return [_measure_one(q, evidence, image, reason) for q in questions]


async def _measure_subject(
    evidence: Evidence, questions: list[Question], report: ObserveReport
) -> None:
    results = await asyncio.to_thread(_measure_all, evidence, questions)
    for q, result in zip(questions, results, strict=True):
        await report.answer(evidence.subject, q.id, result, _method(q))


async def observe(
    ctx: Context,
    questions: list[Question],
    subjects: list[Evidence],
    report: ObserveReport,
) -> None:
    for evidence in subjects:
        if ctx.stop.is_set():
            return
        kind = evidence.subject.kind
        applicable = [q for q in questions if q.scope == kind]
        if str(evidence.facts.get("media_type", "")).startswith("video/"):
            for q in applicable:
                await report.answer(
                    evidence.subject,
                    q.id,
                    {"unavailable": "Still-image methods cannot evaluate a movie."},
                    _method(q),
                )
            continue
        measured = [q for q in applicable if q.method == "measure"]
        judged = [q for q in applicable if q.method == "judge"]
        if measured:
            await _measure_subject(evidence, measured, report)
        if judged and not ctx.stop.is_set():
            await _judge(ctx, evidence, judged, report)


__all__ = ["MEASUREMENTS", "METHODS", "Subject", "observe"]
