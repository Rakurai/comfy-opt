"""The measurements the plugin declares and answers for `run` questions.

One catalog owns each measurement's ID, label, scope, answer type and applying settings, so
`describe` and `observe` cannot disagree. The image measures reuse
`comfy_opt.core.objective_metrics`; this module only names what they use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from clo.models.plugin import Measurement

from comfy_opt.core.objective_metrics import METRICS_VERSION

AnswerType = Literal["boolean", "integer", "float", "text"]
SubjectScope = Literal["execution", "sample", "output"]

_IMAGE_SETTINGS = {"metrics": METRICS_VERSION}


@dataclass(frozen=True)
class MeasurementSpec:
    """One measurement: what it is called and the only scope and type it answers."""

    measurement_id: str
    label: str
    scope: SubjectScope
    answer_type: AnswerType
    settings: dict[str, str] = field(default_factory=dict)


CATALOG: tuple[MeasurementSpec, ...] = (
    MeasurementSpec("sample_count", "Number of samples in the execution", "execution", "integer"),
    MeasurementSpec("output_width", "Output width in pixels", "output", "integer"),
    MeasurementSpec("output_height", "Output height in pixels", "output", "integer"),
    MeasurementSpec("output_decoded", "Whether the output decodes", "output", "boolean"),
    MeasurementSpec("output_sha256", "SHA-256 digest of the output file", "output", "text"),
    MeasurementSpec("sharpness", "Sharpness", "output", "float", _IMAGE_SETTINGS),
    MeasurementSpec("luminance_mean", "Mean luminance", "output", "float", _IMAGE_SETTINGS),
    MeasurementSpec("luminance_spread", "Luminance spread", "output", "float", _IMAGE_SETTINGS),
    MeasurementSpec(
        "clipped_dark_fraction", "Clipped dark fraction", "output", "float", _IMAGE_SETTINGS
    ),
    MeasurementSpec(
        "clipped_bright_fraction", "Clipped bright fraction", "output", "float", _IMAGE_SETTINGS
    ),
    MeasurementSpec("sample_seed", "Seed realized for the sample", "sample", "integer"),
)

BY_ID: dict[str, MeasurementSpec] = {spec.measurement_id: spec for spec in CATALOG}


def declared_measurements() -> list[Measurement]:
    """The catalog as the `Measurement` entries `describe` reports."""
    return [Measurement(measurement_id=s.measurement_id, label=s.label) for s in CATALOG]
