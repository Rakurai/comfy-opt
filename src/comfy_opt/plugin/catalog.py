"""The measurements the plugin declares and answers, in one catalog for `describe` and `observe`."""

from __future__ import annotations

import hashlib
import io
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from clo.models.plugin import (
    AnswerType,
    AnswerValue,
    Bounds,
    ExecutionResult,
    Measurement,
    Parameter,
    RowKind,
    Settings,
    SubjectScope,
)
from PIL import Image

from comfy_opt.plugin import image_measures


class Unavailable(Exception):  # noqa: N818 - a signal carrying the reason, not an error
    """A measurement cannot be answered for this subject; the message is the reason."""


@dataclass
class OutputFile:
    """One reported output file, read at most once and decoded at most once.

    `directory` is the request's output directory and `relative` the path the report names. A
    path that leaves the directory is never read.
    """

    directory: Path
    relative: str
    _data: bytes | None = field(default=None, init=False, repr=False)
    _image: Image.Image | None = field(default=None, init=False, repr=False)
    _undecodable: str | None = field(default=None, init=False, repr=False)

    def data(self) -> bytes:
        """The file's bytes, or `Unavailable` when it is outside the directory or unreadable."""
        if self._data is None:
            root = self.directory.resolve()
            target = (root / self.relative).resolve()
            if not target.is_relative_to(root):
                raise Unavailable(f"the path {self.relative!r} leaves the output directory")
            try:
                self._data = target.read_bytes()
            except OSError as error:
                raise Unavailable(f"the file {self.relative!r} cannot be read: {error}") from error
        return self._data

    def decode(self) -> Image.Image:
        """The fully decoded image, or `Unavailable` when the bytes are not a whole image."""
        if self._image is None:
            if self._undecodable is not None:
                raise Unavailable(self._undecodable)
            data = self.data()
            try:
                image = Image.open(io.BytesIO(data))
                image.load()
            except Exception as error:  # noqa: BLE001 - Pillow raises several types on bad data
                self._undecodable = f"the file {self.relative!r} does not decode: {error}"
                raise Unavailable(self._undecodable) from error
            self._image = image
        return self._image

    def decoded(self) -> bool:
        try:
            self.decode()
        except Unavailable:
            if self._data is None:
                raise
            return False
        return True


@dataclass(frozen=True)
class MeasurementSpec:
    """A measurement: its identity, the subject it answers, the type it returns, and how."""

    measurement_id: str
    label: str
    scope: SubjectScope
    answer_type: AnswerType
    of_execution: Callable[[ExecutionResult], AnswerValue] | None = None
    of_file: Callable[[OutputFile], AnswerValue] | None = None
    settings: Settings = field(default_factory=dict)

    def description(self) -> Measurement:
        return Measurement(measurement_id=self.measurement_id, label=self.label)

    def row_kind(self) -> RowKind:
        """The `run` question template that asks for this measurement."""
        return RowKind(
            kind_id=f"measure_{self.measurement_id}",
            label=self.label,
            answer_type=self.answer_type,
            source="run",
            subject_scope=self.scope,
            measurement=self.measurement_id,
        )


def _sha256(file: OutputFile) -> str:
    return "sha256:" + hashlib.sha256(file.data()).hexdigest()


CATALOG: tuple[MeasurementSpec, ...] = (
    MeasurementSpec(
        "realized_count",
        "Number of samples the execution realized",
        "execution",
        "integer",
        of_execution=lambda result: result.realized,
    ),
    MeasurementSpec(
        "width",
        "Image width in pixels",
        "output",
        "integer",
        of_file=lambda file: file.decode().width,
    ),
    MeasurementSpec(
        "height",
        "Image height in pixels",
        "output",
        "integer",
        of_file=lambda file: file.decode().height,
    ),
    MeasurementSpec(
        "decoded",
        "Whether the output file decodes as a whole image",
        "output",
        "boolean",
        of_file=OutputFile.decoded,
    ),
    MeasurementSpec(
        "sha256",
        "SHA-256 digest of the output file's bytes",
        "output",
        "text",
        of_file=_sha256,
    ),
)

def _image_measure(
    measurement_id: str, label: str, compute: Callable[[Image.Image], float]
) -> MeasurementSpec:
    def of_file(file: OutputFile) -> float:
        try:
            return image_measures.finite(measurement_id, compute(file.decode()))
        except image_measures.NotFinite as error:
            raise Unavailable(str(error)) from error

    return MeasurementSpec(
        measurement_id,
        label,
        "output",
        "float",
        of_file=of_file,
        settings={"metrics": image_measures.METRICS_VERSION},
    )


CATALOG = CATALOG + (
    _image_measure(
        "sharpness", "Variance of the 4-neighbour Laplacian of luminance", image_measures.sharpness
    ),
    _image_measure(
        "luminance_mean", "Mean luminance in [0, 1]", image_measures.luminance_mean
    ),
    _image_measure(
        "luminance_spread",
        "Standard deviation of luminance in [0, 1]",
        image_measures.luminance_spread,
    ),
    _image_measure(
        "clipped_dark_fraction",
        "Fraction of pixels with luminance exactly 0",
        image_measures.clipped_dark_fraction,
    ),
    _image_measure(
        "clipped_bright_fraction",
        "Fraction of pixels with luminance exactly 255",
        image_measures.clipped_bright_fraction,
    ),
)

BY_ID = {spec.measurement_id: spec for spec in CATALOG}


def describe_measurements() -> list[Measurement]:
    return [spec.description() for spec in CATALOG]


def _judgment(
    kind_id: str, label: str, answer_type: AnswerType, bounds: Bounds | None = None
) -> RowKind:
    return RowKind(
        kind_id=kind_id,
        label=label,
        answer_type=answer_type,
        source="vlm",
        subject_scope="output",
        parameters=[Parameter(name="text", type="text")],
        bounds=bounds,
    )


JUDGMENT_KINDS: tuple[RowKind, ...] = (
    _judgment("judge_yes_no", "Yes or no judgment of one output", "boolean"),
    _judgment(
        "judge_rating",
        "Rating of one output from 0.0 to 1.0",
        "float",
        Bounds(min=0.0, max=1.0),
    ),
    _judgment("judge_text", "Free-text judgment of one output", "text"),
)


def describe_row_kinds() -> list[RowKind]:
    """One `run` template per catalog entry, then the judgment templates."""
    return [spec.row_kind() for spec in CATALOG] + list(JUDGMENT_KINDS)
