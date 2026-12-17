"""A scorer that answers from a script, for tests of what the evaluator does with scores."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from comfy_opt.evaluator import AnalystIdentity, ScoringError


class ScriptedScorer:
    """Scores the n-th image it is shown with the n-th row; a row of None raises."""

    identity = AnalystIdentity(kind="stub", analyst="scripted")

    def __init__(self, *rows: Mapping[str, float] | None) -> None:
        self._rows = list(rows)
        self.seen: list[Path] = []

    def score(self, image: Path, axes: Sequence[str]) -> Mapping[str, float]:
        self.seen.append(image)
        row = self._rows.pop(0)
        if row is None:
            raise ScoringError("could not score")
        return row


def flat(value: float) -> dict[str, float]:
    """A row that scores every axis of the evaluator test goal `value`, so the blend is `value`."""
    return {"adherence": value, "realism": value, "composition": value}
