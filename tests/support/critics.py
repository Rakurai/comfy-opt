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


type Reply = Mapping[str, float] | Unavailable | Malformed


class ScriptedCritic:
    """Answers the n-th image with the n-th reply.

    A mapping reply scores the axes it names and detects every element of the view from
    `detections` (default `present`). `seen` records each image and the view it came with.
    """

    def __init__(self, *replies: Reply, detections: Mapping[str, str] | None = None) -> None:
        self._replies = list(replies)
        self._detections = dict(detections or {})
        self.seen: list[tuple[Path, Any]] = []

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
        from comfy_opt.core.analysis import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
            AnalystMalformed,
            AnalystUnavailable,
            AxisFinding,
            Critique,
            ElementFinding,
        )

        self.seen.append((image, view))
        reply = self._replies.pop(0)
        if isinstance(reply, Unavailable):
            raise AnalystUnavailable(reply.message)
        if isinstance(reply, Malformed):
            raise AnalystMalformed(reply.message)
        return Critique(
            axes={
                name: AxisFinding(score=score, rationale=RATIONALE)
                for name, score in reply.items()
            },
            elements={
                item.name: ElementFinding(
                    detection=self._detections.get(item.name, "present"), note=NOTE
                )
                for item in view.elements
            },
            issues=(ISSUE,),
            positive_traits=(TRAIT,),
            improvement_pressure=PRESSURE,
        )
