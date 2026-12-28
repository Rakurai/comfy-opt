"""Helpers for tests that drive `observe` with Optimus's published request and local images."""

from __future__ import annotations

import copy
import io
import json
from pathlib import Path
from typing import Any

from clo.models.plugin import Observation, ObservationRequest
from PIL import Image

from tests.support.plugin import FIXTURES

REQUEST_FIXTURE = FIXTURES / "optimus" / "observation-request.json"

Key = tuple[str, str | None, str | None]


def png_bytes(width: int = 8, height: int = 4, grey: int | None = None) -> bytes:
    """A whole PNG: grey when `grey` is given, otherwise a coloured fill."""
    colour = (grey, grey, grey) if grey is not None else (200, 30, 30)
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format="PNG")
    return buffer.getvalue()


def white_centre_png() -> bytes:
    """Five by five black with one white centre pixel."""
    image = Image.new("L", (5, 5), 0)
    image.putpixel((2, 2), 255)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def truncated_png() -> bytes:
    """A PNG cut off mid-stream: it has a valid header and does not decode."""
    whole = png_bytes(64, 64)
    return whole[: len(whole) // 2]


def fixture_document() -> dict[str, Any]:
    """Optimus's request exactly as published: a fresh copy to edit."""
    document: dict[str, Any] = json.loads(REQUEST_FIXTURE.read_text())
    return copy.deepcopy(document)


def question(
    measurement: str | None,
    answer_type: str,
    scope: str = "output",
    question_id: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """A `run` question as the wire carries it."""
    return {
        "question_id": question_id or f"{measurement}-{scope}",
        "text": "observable property",
        "answer_type": answer_type,
        "source": "run",
        "subject_scope": scope,
        "measurement": measurement,
        **fields,
    }


def observation_request(
    output_dir: Path, document: dict[str, Any] | None = None
) -> ObservationRequest:
    """The request in `document` (default: the published fixture) with its output directory
    moved to `output_dir`."""
    raw = document if document is not None else fixture_document()
    raw["request"]["output_dir"] = str(output_dir)
    return ObservationRequest.model_validate(raw)


def write_outputs(output_dir: Path, files: dict[str, bytes]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (output_dir / name).write_bytes(data)


def answers_by_subject(answers: list[Observation]) -> dict[Key, Observation]:
    """Observations keyed by question, sample and output; fails on a duplicate answer."""
    keyed = {(a.question_id, a.subject.sample_id, a.subject.output_id): a for a in answers}
    assert len(keyed) == len(answers)
    return keyed
