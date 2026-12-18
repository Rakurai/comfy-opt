"""Assessing a retained execution offline: a scripted analyst, and what an assessment leaves.

The tests call the assessment entry points only through `assess` and `observations` here. Their
module (the one `tests.support.execution` names), function names, keyword arguments and the
attributes of what they return are provisional, as the execution ones were: `_observed` maps
whatever the implementation returns onto `Observed`, and changing a provisional name means editing
this file alone. Nothing here judges, scores or stores anything.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from clo.models.evaluation import ConstraintStatus, EvaluationResult

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.goal import Goal
from tests.support.critics import Reply, ScriptedCritic
from tests.support.execution import PRODUCT_MODULE, Driver, Ids, product
from tests.support.goals import axis, goal_document, load

FIRST = Ids()
"""The attempt the execution tests render first."""

PRIMARY = "weighted_blend"
"""The aggregate a search treats as its primary: the evaluator's blend of the criteria's axes."""


class RecordingCritic(ScriptedCritic):
    """A scripted analyst that keeps the bytes of each image at the moment it was shown it, so a
    test can tell the retained bytes from any other file, whatever happens to the file later."""

    def __init__(self, *replies: Reply, model: str | None = None) -> None:
        super().__init__(*replies)
        self._model = model
        self.bytes_seen: list[bytes | None] = []

    @property
    def identity(self) -> Any:
        base = super().identity
        return base if self._model is None else dataclasses.replace(base, analyst_model=self._model)

    def critique(self, image: Path, view: Any) -> Any:
        self.bytes_seen.append(image.read_bytes() if image.is_file() else None)
        return super().critique(image, view)


def criteria(*axes: tuple[str, float], forbidden: tuple[str, ...] = ()) -> Goal:
    """Criteria for one assessment: weighted axes, and elements that must be absent."""
    return load(
        goal_document(
            axes=[axis(name, weight) for name, weight in axes],
            forbidden_elements=list(forbidden),
        )
    )


@dataclass(frozen=True)
class MediaSeen:
    """One expected output as one assessment found it. `sha256` is `None` for an output that was
    never retained."""

    node_id: str
    sha256: str | None
    scores: Mapping[str, float] | None
    gaps: tuple[str, ...]


@dataclass(frozen=True)
class Observed:
    """What a person or a search can read of one assessment."""

    state: str
    """`measured` when at least one output was scored, `gap` when none was, `refused` when the
    assessment was not made."""
    objections: tuple[str, ...] = ()
    assessment_id: str | None = None
    operation_id: str | None = None
    iteration_id: str | None = None
    attempt_id: str | None = None
    criteria: tuple[str, ...] = ()
    """The axes the analyst was asked about."""
    analyst: str | None = None
    analyst_model: str | None = None
    analyst_prompt_version: str | None = None
    evaluator_version: str | None = None
    media: tuple[MediaSeen, ...] = ()
    aggregates: Mapping[str, float] = field(default_factory=dict)
    constraints: Mapping[str, ConstraintStatus] = field(default_factory=dict)


def _entry(name: str) -> Callable[..., Any]:
    module = product()
    try:
        entry: Callable[..., Any] = getattr(module, name)
    except AttributeError as error:
        raise AssertionError(
            f"the assessment interface {PRODUCT_MODULE}.{name} is not provided yet"
        ) from error
    return entry


def _observed(raw: Any) -> Observed:
    """Map the implementation's result onto `Observed`. Provisional attribute names."""
    media = tuple(
        MediaSeen(
            node_id=output.identity.node_id,
            sha256=output.sha256,
            scores=None if output.scores is None else dict(output.scores),
            gaps=tuple(entry.kind for entry in output.missing_evidence),
        )
        for replica in raw.manifest.replicas
        for output in replica.outputs
    )
    evaluator = raw.manifest.evaluator
    return Observed(
        state="measured" if any(m.scores is not None for m in media) else "gap",
        assessment_id=raw.assessment_id,
        operation_id=raw.operation_id,
        iteration_id=raw.iteration_id,
        attempt_id=raw.attempt_id,
        criteria=tuple(axis.name for axis in raw.criteria.axes),
        analyst=evaluator.components.analyst,
        analyst_model=evaluator.components.analyst_model,
        analyst_prompt_version=evaluator.components.analyst_prompt_version,
        evaluator_version=evaluator.version,
        media=media,
        aggregates=dict(raw.result.aggregate_metrics),
        constraints=dict(raw.result.constraints),
    )


def assess(
    driver: Driver,
    assessment_id: str,
    goal: Goal,
    critic: ScriptedCritic,
    ids: Ids = FIRST,
) -> Observed:
    """Measure one retained attempt with `critic` under `goal`'s criteria. The call is given the
    store and the analyst and nothing else: no checkout, no service."""
    module = product()
    try:
        raw = _entry("assess")(
            driver.store,
            assessment_id=assessment_id,
            criteria=goal,
            critic=critic,
            **ids.kwargs(),
        )
    except (ComfyOptError, module.Refusal) as error:
        objections = getattr(error, "objections", None) or (str(error),)
        return Observed(state="refused", objections=tuple(objections))
    return _observed(raw)


def observations(driver: Driver, ids: Ids = FIRST) -> dict[str, Observed]:
    """Every assessment an attempt holds, read from the store alone, by assessment identity."""
    found = [_observed(raw) for raw in _entry("assessments")(driver.store, **ids.kwargs())]
    return {str(seen.assessment_id): seen for seen in found}


def as_result(seen: Observed) -> EvaluationResult:
    """The native numbers and constraint verdicts as optimus's own result type holds them."""
    return EvaluationResult(
        aggregate_metrics=dict(seen.aggregates), constraints=dict(seen.constraints)
    )


def files(root: Path) -> dict[Path, bytes]:
    """Every file under `root` with its bytes."""
    return {path: path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def survivors(before: Mapping[Path, bytes]) -> dict[Path, bytes | None]:
    """What each file in `before` holds now, `None` for one that is gone."""
    return {path: path.read_bytes() if path.is_file() else None for path in before}
