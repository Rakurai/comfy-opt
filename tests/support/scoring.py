"""A critic that answers from a script of score rows, for tests of what the evaluator does with
scores."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from comfy_opt.core.analysis import (
    AnalystUnavailable,
    AnalystView,
    AxisFinding,
    Critique,
    ElementFinding,
)
from comfy_opt.evaluator import AnalystIdentity


class ScriptedScorer:
    """Scores the n-th image it is shown with the n-th row and finds every element present; a
    row of None raises `AnalystUnavailable`."""

    identity = AnalystIdentity(kind="stub", analyst="scripted")

    def __init__(self, *rows: Mapping[str, float] | None) -> None:
        self._rows = list(rows)
        self.seen: list[Path] = []

    def critique(self, image: Path, view: AnalystView) -> Critique:
        self.seen.append(image)
        row = self._rows.pop(0)
        if row is None:
            raise AnalystUnavailable("could not score")
        return Critique(
            axes={name: AxisFinding(score=score, rationale="") for name, score in row.items()},
            elements={
                item.name: ElementFinding(detection="present", note="") for item in view.elements
            },
            issues=(),
            positive_traits=(),
            improvement_pressure="",
        )


def flat(value: float) -> dict[str, float]:
    """A row that scores every axis of the evaluator test goal `value`, so the blend is `value`."""
    return {"adherence": value, "realism": value, "composition": value}
