"""Equip-agents slice 3, R7 (story criterion 9): the question templates the caller's form offers.

A template is a `RowKind`. Each declared measurement has one `run` template, and the judgment
templates cover the answer shapes the observer returns.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from clo.models.plugin import RowKind

from tests.support.observation import (
    fixture_document,
    observation_request,
    png_bytes,
    write_outputs,
)
from tests.support.plugin import make_plugin


def _kinds() -> list[RowKind]:
    return list(make_plugin().describe().row_kinds)


def _run_kinds() -> list[RowKind]:
    return [kind for kind in _kinds() if kind.source == "run"]


def _judgment_kinds() -> list[RowKind]:
    return [kind for kind in _kinds() if kind.source == "vlm"]


def _question(kind: RowKind) -> dict[str, Any]:
    """The question a form would compose from the template, as the wire carries it."""
    return {
        "question_id": f"asked-{kind.kind_id}",
        "text": kind.label,
        "answer_type": kind.answer_type,
        "source": kind.source,
        "subject_scope": kind.subject_scope,
        "measurement": kind.measurement,
        "kind_id": kind.kind_id,
    }


def test_a_question_composed_from_each_run_template_is_answered_not_refused(
    tmp_path: Path,
) -> None:
    """A template whose scope or type disagrees with what `observe` answers would offer the
    caller a question that always comes back unavailable. Every advertised measurement has a
    template and every template yields one answer for the single output."""
    declared = [m.measurement_id for m in make_plugin().describe().measurements]
    assert declared
    assert sorted(kind.measurement or "" for kind in _run_kinds()) == sorted(declared)

    output_dir = tmp_path / "outputs"
    write_outputs(output_dir, {"portrait.png": png_bytes(8, 4, grey=90)})
    document = fixture_document()
    document["questions"] = [_question(kind) for kind in _run_kinds()]
    document["result"]["outputs"] = [
        output for output in document["result"]["outputs"] if output["path"] == "portrait.png"
    ]

    answers = make_plugin().observe(observation_request(output_dir, document))

    assert len(answers) == len(declared)
    for answer in answers:
        assert answer.availability == "available", (answer.question_id, answer.reason)


def test_the_judgment_templates_are_yes_or_no_a_bounded_rating_and_free_text() -> None:
    shapes = sorted(
        (kind.answer_type, kind.bounds.min if kind.bounds else None,
         kind.bounds.max if kind.bounds else None)
        for kind in _judgment_kinds()
    )

    assert shapes == [("boolean", None, None), ("float", 0.0, 1.0), ("text", None, None)]
    for kind in _judgment_kinds():
        assert kind.subject_scope == "output", kind.kind_id
        assert kind.measurement is None, kind.kind_id
        # Without a text parameter every composed question would read alike.
        assert any(p.type == "text" for p in kind.parameters or []), kind.kind_id
