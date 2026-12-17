"""E8: the analyst's view of the goal, and the response schema a critique must match exactly.

The schema is the wire contract with the vision endpoint: it requires every axis and element by
name, so a model that answers under the schema cannot leave one out, and the same view checks
the answer. Expected answers are written out by hand.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from comfy_opt.core.analysis import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
    AnalystView,
    CritiqueInvalid,
    ViewItem,
    analyst_view,
    parse_critique,
    response_schema,
)

from tests.support.checks import SECRET
from tests.support.goals import axis, goal_document, load

VIEW = AnalystView(
    axes=(ViewItem(name="adherence", description="Shows a red apple"),),
    elements=(
        ViewItem(name="apple", description="A red apple"),
        ViewItem(name="text", description=None),
    ),
)


def good_answer(**changes: Any) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "axes": {"adherence": {"score": 0.75, "rationale": "A red apple fills the frame."}},
        "elements": {
            "apple": {"detection": "present", "note": "Centred."},
            "text": {"detection": "absent", "note": "No lettering."},
        },
        "issues": ["The background is flat."],
        "positive_traits": ["Crisp edges."],
        "improvement_pressure": "More texture on the skin.",
    }
    answer.update(changes)
    return answer


def test_the_view_lists_axes_then_elements_with_sidecar_descriptions_winning() -> None:
    document = goal_document(
        axes=[axis("adherence", 3, "From the goal file"), axis("realism", 1)],
        required_elements=[{"name": "apple", "description": "A red apple"}],
        optional_elements=["table"],
        forbidden_elements=[{"name": "text", "description": "Any lettering"}],
    )
    sidecar = {"axis_descriptions": {"adherence": SECRET}, "element_descriptions": {"text": SECRET}}

    view = analyst_view(load(document, sidecar))

    assert view.axes == (
        ViewItem(name="adherence", description=SECRET),
        ViewItem(name="realism", description="What realism means"),
    )
    assert view.elements == (
        ViewItem(name="apple", description="A red apple"),
        ViewItem(name="table", description=None),
        ViewItem(name="text", description=SECRET),
    )


def test_without_a_sidecar_the_view_takes_the_goal_files_descriptions() -> None:
    view = analyst_view(load(goal_document()))

    assert [item.name for item in view.axes] == ["adherence", "realism", "composition"]
    assert view.axes[0].description == "What adherence means"
    assert view.elements == ()


def test_the_schema_requires_every_axis_and_element_by_name_and_nothing_else() -> None:
    schema = response_schema(VIEW)

    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "axes",
        "elements",
        "issues",
        "positive_traits",
        "improvement_pressure",
    }
    axes = schema["properties"]["axes"]
    assert (axes["required"], axes["additionalProperties"]) == (["adherence"], False)
    finding = axes["properties"]["adherence"]
    assert set(finding["required"]) == {"score", "rationale"}
    score = finding["properties"]["score"]
    assert (score["minimum"], score["maximum"]) == (0, 1)
    elements = schema["properties"]["elements"]
    assert (elements["required"], elements["additionalProperties"]) == (["apple", "text"], False)
    detection = elements["properties"]["apple"]["properties"]["detection"]
    assert sorted(detection["enum"]) == ["absent", "not_judged", "present"]
    json.dumps(schema)


def test_a_matching_answer_parses_into_findings_detections_and_prose() -> None:
    critique = parse_critique(VIEW, json.dumps(good_answer()))

    assert critique.axes["adherence"].score == 0.75
    assert critique.axes["adherence"].rationale == "A red apple fills the frame."
    assert {name: e.detection for name, e in critique.elements.items()} == {
        "apple": "present",
        "text": "absent",
    }
    assert tuple(critique.issues) == ("The background is flat.",)
    assert tuple(critique.positive_traits) == ("Crisp edges.",)
    assert critique.improvement_pressure == "More texture on the skin."


@pytest.mark.parametrize(
    "text",
    [
        "not json at all",
        json.dumps(good_answer(axes={})),
        json.dumps(
            good_answer(
                axes={
                    "adherence": {"score": 0.5, "rationale": "x"},
                    "extra": {"score": 0.5, "rationale": "x"},
                }
            )
        ),
        json.dumps(good_answer(axes={"adherence": {"score": 1.2, "rationale": "x"}})),
        json.dumps(good_answer(axes={"adherence": {"score": -0.1, "rationale": "x"}})),
        json.dumps(good_answer(axes={"adherence": {"score": True, "rationale": "x"}})),
        json.dumps(good_answer(elements={"apple": {"detection": "present", "note": "x"}})),
        json.dumps(
            good_answer(
                elements={
                    "apple": {"detection": "maybe", "note": "x"},
                    "text": {"detection": "absent", "note": "x"},
                }
            )
        ),
        json.dumps({k: v for k, v in good_answer().items() if k != "improvement_pressure"}),
    ],
    ids=[
        "not json",
        "an axis missing",
        "an axis not in the view",
        "a score above one",
        "a score below zero",
        "a boolean score",
        "an element missing",
        "a detection outside the vocabulary",
        "no improvement pressure",
    ],
)
def test_an_answer_that_does_not_match_the_view_is_rejected(text: str) -> None:
    with pytest.raises(CritiqueInvalid):
        parse_critique(VIEW, text)
