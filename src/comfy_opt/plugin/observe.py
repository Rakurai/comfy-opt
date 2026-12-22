"""The plugin's `observe` hook: answer the rubric's `run` questions and record every output.

Each question is answered once per subject of its scope, as an `Observation` that is available
with one finite value of the declared type or unavailable with a reason; nothing is defaulted or
estimated. `observations.json` in the evidence directory keeps one record per output and the
returned observations. Each file is read again, because `observe` receives only the request and
the result. The hook contacts no ComfyUI and changes no output file.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Any

from clo.models.plugin import (
    AnswerValue,
    ExecutionResult,
    Identity,
    Observation,
    ObservationRequest,
    OutputRecord,
    Provenance,
    Question,
    SampleRecord,
    Subject,
)
from PIL import Image

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.media import ImageProbe, probe_image
from comfy_opt.core.objective_metrics import measure
from comfy_opt.core.run_record import ObjectiveMetrics
from comfy_opt.plugin import evidence
from comfy_opt.plugin.measurements import BY_ID, MeasurementSpec

OBSERVATIONS_FILE = "observations.json"

_IMAGE_MEASURES: dict[str, Callable[[ObjectiveMetrics], float]] = {
    "sharpness": lambda m: m.sharpness,
    "luminance_mean": lambda m: m.luminance_mean,
    "luminance_spread": lambda m: m.luminance_std,
    "clipped_dark_fraction": lambda m: m.clipped_dark,
    "clipped_bright_fraction": lambda m: m.clipped_bright,
}


class _Unavailable(Exception):
    """A subject whose value cannot be produced; the message is the recorded reason."""


class _OutputFile:
    """One retained output read at most once: its probe and, when needed, its measures."""

    def __init__(self, evidence_dir: Path, output: OutputRecord) -> None:
        self.output = output
        stored = evidence.locate(evidence_dir, output.evidence.path)
        self.probe: ImageProbe | None = probe_image(stored) if stored is not None else None
        self._stored: Path | None = stored
        self._metrics: ObjectiveMetrics | None = None
        self._failure: str | None = None

    def probed(self) -> ImageProbe:
        if self.probe is None:
            raise _Unavailable("the output's evidence path is not a file inside the evidence")
        return self.probe

    def decoded(self) -> ImageProbe:
        probe = self.probed()
        if not probe.decoded:
            raise _Unavailable(probe.error or "the output file does not decode as an image")
        return probe

    def metrics(self) -> ObjectiveMetrics:
        self.decoded()
        stored = self._stored
        if stored is None:
            raise _Unavailable("the output's evidence path is not a file inside the evidence")
        if self._failure is not None:
            raise _Unavailable(self._failure)
        if self._metrics is None:
            try:
                with Image.open(stored) as image:
                    image.load()
                    self._metrics = measure(image)
            except Exception as error:  # noqa: BLE001 - Pillow raises many types for bad content
                self._failure = f"cannot measure the image: {type(error).__name__}: {error}"
                raise _Unavailable(self._failure) from error
        return self._metrics


def observe_outputs(request: ObservationRequest, identity: Identity) -> Sequence[Observation]:
    """Answer `request.questions` and write the observation records.

    Raises `ComfyOptError` (`unsupported_rubric`) when a question is not a `run` question, before
    anything is written. Returns one `Observation` per question and subject, in question order
    and then subject order: the execution, each sample, each output.
    """
    unsupported = [q for q in request.questions if q.source != "run"]
    if unsupported:
        raise ComfyOptError(
            "unsupported_rubric",
            f"observe answers only run questions; {len(unsupported)} question(s) name "
            "another source",
            {"questions": ", ".join(q.question_id for q in unsupported)},
        )
    evidence_dir = request.request.evidence_dir
    result = request.result
    files = [_OutputFile(evidence_dir, output) for output in result.outputs]
    execution_id = request.request.execution_id
    answers = [
        answer
        for question in request.questions
        for answer in _answer_question(question, execution_id, result, files, identity)
    ]
    records = [_record(evidence_dir, output) for output in result.outputs]
    _write(
        evidence_dir,
        {"outputs": records, "observations": [a.model_dump(mode="json") for a in answers]},
    )
    return answers


def _answer_question(
    question: Question,
    execution_id: str,
    result: ExecutionResult,
    files: list[_OutputFile],
    identity: Identity,
) -> list[Observation]:
    spec = BY_ID.get(question.measurement) if question.measurement is not None else None
    problem = _mismatch(question, spec)
    if question.subject_scope == "execution":
        return [
            _observation(
                question,
                Subject(execution_id=execution_id),
                identity,
                spec,
                None,
                lambda: _execution_value(spec, result),
                problem,
            )
        ]
    if question.subject_scope == "sample":
        return [
            _observation(
                question,
                Subject(execution_id=execution_id, sample_id=sample.sample_id),
                identity,
                spec,
                None,
                partial(_sample_value, spec, sample),
                problem,
            )
            for sample in result.samples
        ]
    return [
        _observation(
            question,
            Subject(
                execution_id=execution_id,
                sample_id=file.output.sample_id,
                output_id=file.output.output_id,
            ),
            identity,
            spec,
            file,
            partial(_output_value, spec, file),
            problem,
        )
        for file in files
    ]


def _sample_value(spec: MeasurementSpec | None, sample: SampleRecord) -> AnswerValue:
    if spec is None or spec.measurement_id != "sample_seed":
        raise _Unavailable("the plugin cannot measure this sample question")
    seeds = list(sample.realized_inputs.values())
    if not seeds:
        raise _Unavailable("the sample realized no seed input")
    if len(seeds) > 1:
        raise _Unavailable(
            f"the sample realized {len(seeds)} seed inputs, so no single seed answers"
        )
    seed = seeds[0]
    if not isinstance(seed, int):
        raise _Unavailable("the sample's realized seed is not an integer")
    return seed


def _mismatch(question: Question, spec: MeasurementSpec | None) -> str | None:
    if question.measurement is None:
        return "the question names no measurement"
    if spec is None:
        return f"the plugin declares no measurement {question.measurement!r}"
    if question.subject_scope != spec.scope:
        return f"{spec.measurement_id} answers {spec.scope} scope, not {question.subject_scope}"
    if question.answer_type != spec.answer_type:
        return f"{spec.measurement_id} answers {spec.answer_type}, not {question.answer_type}"
    return None


def _observation(
    question: Question,
    subject: Subject,
    identity: Identity,
    spec: MeasurementSpec | None,
    file: _OutputFile | None,
    produce: Callable[[], AnswerValue],
    problem: str | None,
) -> Observation:
    value: AnswerValue | None = None
    reason = problem
    if problem is None:
        try:
            value = _admit(question, produce())
        except _Unavailable as unavailable:
            value, reason = None, str(unavailable)
    provenance = Provenance(
        plugin=identity.plugin,
        revision=identity.revision,
        measurement=spec.measurement_id if spec is not None else None,
        settings=dict(spec.settings) if spec is not None else {},
        evidence=[file.output.evidence] if file is not None else [],
    )
    return Observation(
        subject=subject,
        question_id=question.question_id,
        source=question.source,
        availability="available" if reason is None else "unavailable",
        value=value,
        reason=reason,
        output=file.output if file is not None else None,
        provenance=provenance,
    )


def _execution_value(spec: MeasurementSpec | None, result: ExecutionResult) -> AnswerValue:
    if spec is not None and spec.measurement_id == "sample_count":
        return len(result.samples)
    raise _Unavailable("the plugin cannot measure this execution question")


def _output_value(spec: MeasurementSpec | None, file: _OutputFile) -> AnswerValue:
    if spec is None:
        raise _Unavailable("the plugin cannot measure this output question")
    name = spec.measurement_id
    if name == "output_decoded":
        return file.probed().decoded
    if name == "output_sha256":
        digest = file.probed().sha256
        if digest is None:
            raise _Unavailable(file.probed().error or "the output file cannot be read")
        return evidence.DIGEST_PREFIX + digest
    if name in ("output_width", "output_height"):
        probe = file.decoded()
        number = probe.width if name == "output_width" else probe.height
        if number is None:
            raise _Unavailable("the decoded output has no dimensions")
        return number
    if name in _IMAGE_MEASURES:
        return _IMAGE_MEASURES[name](file.metrics())
    raise _Unavailable("the plugin cannot measure this output question")


def _is_type(value: object, answer_type: str) -> bool:
    if answer_type == "boolean":
        return isinstance(value, bool)
    if answer_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if answer_type == "float":
        return isinstance(value, float)
    return isinstance(value, str)


def _admit(question: Question, value: AnswerValue) -> AnswerValue:
    """The value when it has the question's type, is finite and meets its bounds and allowed
    values; otherwise `_Unavailable`. Types compare strictly."""
    if not _is_type(value, question.answer_type):
        raise _Unavailable(f"the value is not a {question.answer_type}")
    if isinstance(value, float) and not math.isfinite(value):
        raise _Unavailable("the value is not finite")
    if question.bounds is not None and not isinstance(value, (bool, str)):
        low, high = question.bounds.min, question.bounds.max
        if (low is not None and value < low) or (high is not None and value > high):
            raise _Unavailable("the value is outside the question's bounds")
    allowed = question.allowed_values
    if allowed is not None and not any(
        type(item) is type(value) and item == value for item in allowed
    ):
        raise _Unavailable("the value is not among the question's allowed values")
    return value


def _record(evidence_dir: Path, output: OutputRecord) -> dict[str, Any]:
    reference = output.evidence
    stored = evidence.locate(evidence_dir, reference.path)
    probe = probe_image(stored) if stored is not None else None
    record: dict[str, Any] = {
        "output_id": output.output_id,
        "sample_id": output.sample_id,
        "file": reference.path,
        "sha256": (
            evidence.DIGEST_PREFIX + probe.sha256
            if probe is not None and probe.sha256 is not None
            else reference.digest
        ),
        "decoded": probe is not None and probe.decoded,
    }
    if probe is not None and probe.decoded:
        record["width"] = probe.width
        record["height"] = probe.height
    return record


def _write(evidence_dir: Path, document: dict[str, Any]) -> None:
    handle, temporary = tempfile.mkstemp(dir=evidence_dir, prefix=f".{OBSERVATIONS_FILE}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(document, file, indent=2)
            file.write("\n")
        os.replace(temporary, evidence_dir / OBSERVATIONS_FILE)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
