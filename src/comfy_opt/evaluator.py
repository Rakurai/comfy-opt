"""The plugin evaluator (ADR-0017): score a run's evidence and write its manifest.

The stub scorer stands in for the vision analyst and objective metrics, which belong to the
evaluator feature. Never imports optimus; the adapter wraps `Evaluation` as `EvaluationResult`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from comfy_opt.core.run_record import ResultsManifest, RunEvidence

STUB_EVALUATOR_VERSION = "stub-1"
STUB_SCORE = 0.0


class ScoringError(Exception):
    """A scorer could not score the image it was given."""


class Scorer(Protocol):
    def score(self, image: Path, axes: Sequence[str]) -> Mapping[str, float]:
        """One score in [0, 1] for each of `axes`, or raise `ScoringError`."""
        ...


class StubScorer:
    """Scores every axis `STUB_SCORE`: structurally valid, and no assessment of the image."""

    def score(self, image: Path, axes: Sequence[str]) -> Mapping[str, float]:
        raise NotImplementedError


@dataclass(frozen=True)
class Evaluation:
    aggregate_metrics: dict[str, float]
    details: dict[str, Any]
    manifest: ResultsManifest


def evaluate_run(target: Path, evidence: RunEvidence, scorer: Scorer | None = None) -> Evaluation:
    """Write the run's manifest, then its final status, and return the optimus-facing result.

    Comparable evidence is scored per decoded output with `scorer` (default `StubScorer`);
    aggregates are the per-axis median across scored outputs plus `weighted_blend` under the
    goal's normalized axis weights. Evidence that is not comparable yields no scores and empty
    aggregates, and its manifest and status read `failed`.
    """
    raise NotImplementedError
