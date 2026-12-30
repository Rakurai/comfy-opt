"""Observe: deterministic image and run measurements, and grouped visual judgments (C6)."""

from __future__ import annotations

import asyncio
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


JUDGE_SYSTEM_PROMPT = (
    "You answer questions about one image. Judge only what is visible in it.\n"
    "Reference images show what a question compares against. Never score a reference.\n"
    "Use null when the image cannot settle the question. Do not guess from the likely prompt.\n"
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
        lines.append(f"{key} ({_expectation(q)}): {q.text}{compare}")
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
    method = Method(model=agents.model, settings={})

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
        method = Method(model=agents.model)
        for _, q, _ in keyed:
            await unavailable(q, f"the judgment failed ({type(error).__name__})")
        return
    method = Method(model=agents.model)
    for key, q, _ in keyed:
        value = _typed(q, result.get(key))
        if value is None:
            await unavailable(q, "the judge gave no usable answer")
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
