"""Observe: deterministic image and run measurements, and grouped visual judgments (C6)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from loam.adapter import AgentAssignment, Context, Evidence, ObserveReport
from loam.models import Method, Question, Subject, Value
from PIL import Image

from comfy_opt.observe_measures import METRICS_VERSION, NotFinite, finite, sharpness

MEASUREMENTS: list[dict[str, Any]] = [
    {
        "id": "width",
        "text": "Width of the output image in pixels.",
        "scope": "output",
        "type": "integer",
        "method": "measure",
        "measurement": "width",
        "unit": "px",
        "parameters": {},
        "min": 1,
        "max": None,
        "choices": [],
    },
    {
        "id": "height",
        "text": "Height of the output image in pixels.",
        "scope": "output",
        "type": "integer",
        "method": "measure",
        "measurement": "height",
        "unit": "px",
        "parameters": {},
        "min": 1,
        "max": None,
        "choices": [],
    },
    {
        "id": "decodable",
        "text": "Whether the output file decodes as an image.",
        "scope": "output",
        "type": "boolean",
        "method": "measure",
        "measurement": "decodable",
        "unit": None,
        "parameters": {},
        "min": None,
        "max": None,
        "choices": [],
    },
    {
        "id": "sharpness",
        "text": (
            "Variance of the 4-neighbour Laplacian of the luminance in [0, 1]; "
            f"higher is sharper ({METRICS_VERSION})."
        ),
        "scope": "output",
        "type": "number",
        "method": "measure",
        "measurement": "sharpness",
        "unit": None,
        "parameters": {},
        "min": 0,
        "max": None,
        "choices": [],
    },
    {
        "id": "completed",
        "text": "Number of samples of the run that completed with a usable output.",
        "scope": "run",
        "type": "integer",
        "method": "measure",
        "measurement": "completed",
        "unit": "samples",
        "parameters": {},
        "min": 0,
        "max": None,
        "choices": [],
    },
]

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
    "sharpness": lambda image: finite("sharpness", sharpness(image)),
}


async def _measure_one(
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


def _judge_instructions(questions: list[Question]) -> str:
    lines = [
        "Look at the attached image and answer every question about it.",
        "Answer only from what the image shows. Use null for a question that cannot be",
        "answered from this image. Honour each question's type, bounds and choices.",
        "",
    ]
    for q in questions:
        parts = [f"- {q.id}: {q.text}", f"type={q.type}"]
        if q.min is not None or q.max is not None:
            parts.append(f"min={q.min} max={q.max}")
        if q.choices:
            parts.append(f"choices={json.dumps(q.choices)}")
        if q.parameters:
            parts.append(f"parameters={json.dumps(q.parameters, sort_keys=True)}")
        lines.append("; ".join(parts))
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
        reason = "no judge is available for this assignment"
        for q in questions:
            await report.answer(subject, q.id, {"unavailable": reason}, Method())
        return
    method = Method(model=agents.model, settings={})
    images = [p for p in _image_files(evidence) if p.is_file()]
    if not images:
        for q in questions:
            await report.answer(
                subject, q.id, {"unavailable": "no image file is present to judge"}, method
            )
        return
    for q in questions:
        for value in q.parameters.values():
            for ref in value if isinstance(value, list) else [value]:
                if isinstance(ref, str) and Path(ref).is_absolute() and Path(ref).is_file():
                    images.append(Path(ref))
    try:
        result = await agents.commission(
            AgentAssignment(
                role="image-judge",
                instructions=_judge_instructions(questions),
                files=images,
                tools=[],
                result_schema=_judge_schema(questions),
            )
        )
    except Exception as error:  # noqa: BLE001 - a failed judgment must not stop other subjects
        method.model = agents.model
        reason = f"the judgment failed ({type(error).__name__})"
        for q in questions:
            await report.answer(subject, q.id, {"unavailable": reason}, method)
        return
    method.model = agents.model
    for q in questions:
        value = _typed(q, result.get(q.id))
        if value is None:
            await report.answer(
                subject, q.id, {"unavailable": "the judge gave no usable answer"}, method
            )
        else:
            await report.answer(subject, q.id, {"value": value}, method)


async def _measure_subject(
    evidence: Evidence, questions: list[Question], report: ObserveReport
) -> None:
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
    for q in questions:
        result = await _measure_one(q, evidence, image, reason)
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
        measured = [q for q in applicable if q.method == "measure"]
        judged = [q for q in applicable if q.method == "judge"]
        if measured:
            await _measure_subject(evidence, measured, report)
        if judged and not ctx.stop.is_set():
            await _judge(ctx, evidence, judged, report)


__all__ = ["MEASUREMENTS", "Subject", "observe"]
