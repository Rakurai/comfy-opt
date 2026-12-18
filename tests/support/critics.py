"""A media critic that answers from a script, for tests of what the evaluator does with critiques.

Imports of the code under test are deferred into the helpers, so a missing seam fails the tests
that use it rather than every test at collection.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

RATIONALE = "THE-CRITIC-RATIONALE-77ab"
NOTE = "THE-CRITIC-NOTE-77ab"
ISSUE = "THE-CRITIC-ISSUE-77ab"
TRAIT = "THE-CRITIC-TRAIT-77ab"
PRESSURE = "THE-CRITIC-PRESSURE-77ab"
CRITIC_TEXTS = (RATIONALE, NOTE, ISSUE, TRAIT, PRESSURE)


class Unavailable:
    """A scripted reply: the critic raises `AnalystUnavailable` with `message`."""

    def __init__(self, message: str = "the analyst endpoint could not be reached") -> None:
        self.message = message


class Malformed:
    """A scripted reply: the critic raises `AnalystMalformed` with `message`."""

    def __init__(self, message: str = "the analyst's answer did not match the schema") -> None:
        self.message = message


class Judged:
    """A scripted reply: scores the axes `scores` names and detects the elements `detections`
    names, every other element of the view as `present`."""

    def __init__(
        self, scores: Mapping[str, float], detections: Mapping[str, str] | None = None
    ) -> None:
        self.scores = dict(scores)
        self.detections = dict(detections or {})


type Reply = Mapping[str, float] | Judged | Unavailable | Malformed


class ScriptedCritic:
    """Answers the n-th image with the n-th reply.

    A mapping reply scores the axes it names and detects every element of the view from the
    critic's `detections` (default `present`); a `Judged` reply detects from its own.
    `seen` records each image and the view it came with.
    """

    def __init__(self, *replies: Reply, detections: Mapping[str, str] | None = None) -> None:
        self._replies = list(replies)
        self._detections = dict(detections or {})
        self._uniform: tuple[float, str] | None = None
        self.seen: list[tuple[Path, Any]] = []

    @classmethod
    def uniform(cls, score: float = 0.0, detection: str = "not_judged") -> ScriptedCritic:
        """A critic that answers every image alike: `score` on each axis, `detection` on each
        element of the view."""
        critic = cls()
        critic._uniform = (score, detection)
        return critic

    @property
    def identity(self) -> Any:
        from comfy_opt.evaluator import AnalystIdentity

        return AnalystIdentity(
            kind="pipeline",
            analyst="scripted",
            analyst_model="scripted-model",
            analyst_prompt_version="scripted-1",
        )

    def critique(self, image: Path, view: Any) -> Any:
        from comfy_opt.core.analysis import (
            AnalystMalformed,
            AnalystUnavailable,
            AxisFinding,
            Critique,
            ElementFinding,
        )

        self.seen.append((image, view))
        if self._uniform is not None:
            score, detection = self._uniform
            return Critique(
                axes={i.name: AxisFinding(score=score, rationale=RATIONALE) for i in view.axes},
                elements={
                    i.name: ElementFinding(detection=detection, note=NOTE) for i in view.elements
                },
                issues=(ISSUE,),
                positive_traits=(TRAIT,),
                improvement_pressure=PRESSURE,
            )
        reply = self._replies.pop(0)
        if isinstance(reply, Unavailable):
            raise AnalystUnavailable(reply.message)
        if isinstance(reply, Malformed):
            raise AnalystMalformed(reply.message)
        scores: Mapping[str, float]
        detections: Mapping[str, str]
        if isinstance(reply, Judged):
            scores, detections = reply.scores, reply.detections
        else:
            scores, detections = reply, self._detections
        return Critique(
            axes={
                name: AxisFinding(score=score, rationale=RATIONALE)
                for name, score in scores.items()
            },
            elements={
                item.name: ElementFinding(detection=detections.get(item.name, "present"), note=NOTE)
                for item in view.elements
            },
            issues=(ISSUE,),
            positive_traits=(TRAIT,),
            improvement_pressure=PRESSURE,
        )
