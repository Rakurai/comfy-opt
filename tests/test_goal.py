"""What a goal.yaml may say, how weights normalize, and what it rejects."""

from __future__ import annotations

from typing import Any

import pytest

from tests.support.goals import axis, failure, goal_document, load


def test_a_goal_loads_as_written_with_its_axes_in_order() -> None:
    goal = load(
        goal_document(
            required_elements=["lighthouse", {"name": "sea", "description": "open water"}],
            optional_elements=["gulls"],
            forbidden_elements=[{"name": "text"}],
            pinned_inputs=[{"node_id": 3, "key": "seed", "value": 42}],
        )
    )

    assert goal.task_type == "text_to_image"
    assert [a.name for a in goal.axes] == ["adherence", "realism", "composition"]
    assert goal.axes[0].description == "What adherence means"
    assert [(e.name, e.description) for e in goal.required_elements] == [
        ("lighthouse", None),
        ("sea", "open water"),
    ]
    assert [e.name for e in goal.optional_elements] == ["gulls"]
    assert [e.name for e in goal.forbidden_elements] == ["text"]
    assert [(p.node_id, p.key, p.value) for p in goal.pinned_inputs] == [("3", "seed", 42)]
    assert goal.input_slots == ()


@pytest.mark.parametrize(
    ("weights", "expected"),
    [((3, 1, 1), (0.6, 0.2, 0.2)), ((2, 6), (0.25, 0.75)), ((10,), (1.0,))],
)
def test_axis_weights_are_ratios_normalized_to_sum_to_one(
    weights: tuple[float, ...], expected: tuple[float, ...]
) -> None:
    axes = [axis(f"axis_{i}", w) for i, w in enumerate(weights)]

    goal = load(goal_document(axes=axes))

    assert [a.weight for a in goal.axes] == pytest.approx(expected)


def test_duplicate_axis_names_fail_naming_the_axis() -> None:
    error = failure(goal_document(axes=[axis("adherence", 1), axis("adherence", 2)]))

    assert error.code == "invalid_goal"
    assert "adherence" in error.message
    assert error.details["file"] == "goal.yaml"


@pytest.mark.parametrize("name", ["weighted_blend", "weighted_blend_std", "checks.required_failed"])
def test_an_axis_named_like_an_evaluator_aggregate_is_rejected_naming_it(name: str) -> None:
    error = failure(goal_document(axes=[axis("adherence", 1), axis(name, 1)]))

    assert error.code == "invalid_goal"
    assert repr(name) in error.message


@pytest.mark.parametrize("changes", [{"axes": []}, {"axes": None}, {"drop": "axes"}])
def test_a_goal_without_axes_fails(changes: dict[str, Any]) -> None:
    document = goal_document(**{k: v for k, v in changes.items() if k != "drop"})
    if "drop" in changes:
        del document[changes["drop"]]

    assert "axes" in failure(document).message


@pytest.mark.parametrize("weight", [0, -1, "heavy", True, None])
def test_a_weight_that_is_not_a_positive_number_fails(weight: Any) -> None:
    error = failure(goal_document(axes=[axis("adherence", 1), axis("realism", weight)]))

    assert error.code == "invalid_goal"
    assert "weight" in error.message


def test_an_axis_with_no_description_fails() -> None:
    error = failure(goal_document(axes=[{"name": "realism", "weight": 1}]))

    assert "description" in error.message


@pytest.mark.parametrize("task_type", ["text_to_video", None])
def test_an_unsupported_task_type_fails_naming_the_field(task_type: str | None) -> None:
    assert "task_type" in failure(goal_document(task_type=task_type)).message


def test_an_unknown_key_fails_naming_it_at_any_level() -> None:
    top = failure(goal_document(prompt="a lighthouse"))
    nested = failure(goal_document(axes=[{**axis("adherence", 1), "colour": "red"}]))

    assert "prompt" in top.message
    assert "colour" in nested.message


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        (
            {"pinned_inputs": [{"node_id": "3", "key": "seed", "value": 1}] * 2},
            "3.seed",
        ),
        ({"pinned_inputs": [{"node_id": "3", "key": "seed"}]}, "value"),
        ({"required_elements": ["sea"], "forbidden_elements": ["sea"]}, "sea"),
    ],
    ids=["repeated pin", "pin without a value", "element in two lists"],
)
def test_a_contradictory_or_incomplete_entry_fails_naming_it(
    changes: dict[str, Any], named: str
) -> None:
    error = failure(goal_document(**changes))

    assert error.code == "invalid_goal"
    assert named in error.message
