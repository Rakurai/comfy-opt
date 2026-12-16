"""R1 to R3: what a goal.yaml may say, how weights normalize, and what it rejects.

These tests give `partition_goal` no sidecar, so they depend on parsing and validation alone.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.support.goals import axis, failure, goal_document, load


def test_a_minimal_goal_loads_with_its_axes_in_the_order_written() -> None:
    partition = load(goal_document())

    goal = partition.goal
    assert goal.task_type == "text_to_image"
    assert [a.name for a in goal.axes] == ["adherence", "realism", "composition"]
    assert goal.axes[0].description == "What adherence means"
    assert goal.prompt is None
    assert goal.negative_prompt is None
    assert goal.notes is None
    assert goal.required_elements == goal.optional_elements == goal.forbidden_elements == ()
    assert goal.style_targets == ()
    assert goal.pinned_inputs == ()
    assert goal.extra_context == {}
    assert partition.trusted is None


def test_every_optional_block_loads_as_written() -> None:
    partition = load(
        goal_document(
            prompt="a lighthouse at dusk",
            negative_prompt="blurry",
            required_elements=["lighthouse", {"name": "sea", "description": "open water"}],
            optional_elements=["gulls"],
            forbidden_elements=[{"name": "text"}],
            style_targets=["oil painting", "muted palette"],
            pinned_inputs=[{"node_id": "3", "key": "seed", "value": 42}],
            notes="keep the horizon low",
        )
    )

    goal = partition.goal
    assert goal.prompt == "a lighthouse at dusk"
    assert goal.negative_prompt == "blurry"
    assert [(e.name, e.description) for e in goal.required_elements] == [
        ("lighthouse", None),
        ("sea", "open water"),
    ]
    assert [(e.name, e.description) for e in goal.optional_elements] == [("gulls", None)]
    assert [(e.name, e.description) for e in goal.forbidden_elements] == [("text", None)]
    assert goal.style_targets == ("oil painting", "muted palette")
    assert [(p.node_id, p.key, p.value, p.trusted) for p in goal.pinned_inputs] == [
        ("3", "seed", 42, False)
    ]
    assert goal.notes == "keep the horizon low"


def test_a_pinned_node_id_written_as_a_number_is_the_template_node_id_string() -> None:
    partition = load(goal_document(pinned_inputs=[{"node_id": 3, "key": "seed", "value": 7}]))

    assert partition.goal.pinned_inputs[0].node_id == "3"


@pytest.mark.parametrize(
    ("weights", "expected"),
    [
        ((3, 1, 1), (0.6, 0.2, 0.2)),
        ((1, 1), (0.5, 0.5)),
        ((2, 6), (0.25, 0.75)),
        ((0.5, 0.25, 0.25), (0.5, 0.25, 0.25)),
        ((10,), (1.0,)),
    ],
)
def test_axis_weights_are_ratios_normalized_to_sum_to_one(
    weights: tuple[float, ...], expected: tuple[float, ...]
) -> None:
    axes = [axis(f"axis_{i}", w) for i, w in enumerate(weights)]

    goal = load(goal_document(axes=axes)).goal

    assert [a.weight for a in goal.axes] == pytest.approx(expected)
    assert sum(a.weight for a in goal.axes) == pytest.approx(1.0)


def test_duplicate_axis_names_fail_naming_the_axis() -> None:
    error = failure(
        goal_document(axes=[axis("adherence", 1), axis("realism", 1), axis("adherence", 2)])
    )

    assert error.code == "invalid_goal"
    assert "adherence" in error.message
    assert error.details["file"] == "goal.yaml"


@pytest.mark.parametrize(
    "name", ["weighted_blend", "weighted_blend_std", "checks.required_failed", "checks."]
)
def test_an_axis_named_like_an_evaluator_aggregate_is_rejected_naming_it(name: str) -> None:
    error = failure(goal_document(axes=[axis("adherence", 1), axis(name, 1)]))

    assert error.code == "invalid_goal"
    assert repr(name) in error.message
    assert error.details["file"] == "goal.yaml"


@pytest.mark.parametrize("name", ["weighted_blend_2", "weighted", "checks", "my_checks.x"])
def test_an_axis_that_only_resembles_a_reserved_name_loads(name: str) -> None:
    goal = load(goal_document(axes=[axis("adherence", 1), axis(name, 1)])).goal

    assert [a.name for a in goal.axes] == ["adherence", name]


@pytest.mark.parametrize("changes", [{"axes": []}, {"axes": None}, {"drop": "axes"}])
def test_a_goal_without_axes_fails(changes: dict[str, Any]) -> None:
    document = goal_document(**{k: v for k, v in changes.items() if k != "drop"})
    if "drop" in changes:
        del document[changes["drop"]]

    error = failure(document)

    assert error.code == "invalid_goal"
    assert "axes" in error.message


@pytest.mark.parametrize("weight", [0, -1, -0.5, 0.0, "heavy", True, None])
def test_a_weight_that_is_not_a_positive_number_fails_naming_the_axis(weight: Any) -> None:
    error = failure(goal_document(axes=[axis("adherence", 1), axis("realism", weight)]))

    assert error.code == "invalid_goal"
    assert "realism" in error.message


def test_an_axis_with_no_description_in_either_file_fails_naming_the_axis() -> None:
    undescribed = {"name": "realism", "weight": 1}

    error = failure(goal_document(axes=[axis("adherence", 1), undescribed]))

    assert error.code == "invalid_goal"
    assert "realism" in error.message


@pytest.mark.parametrize("task_type", ["text_to_video", "image_to_image"])
def test_a_task_type_other_than_text_to_image_fails_naming_it(task_type: str) -> None:
    error = failure(goal_document(task_type=task_type))

    assert error.code == "invalid_goal"
    assert error.details["file"] == "goal.yaml"
    assert task_type in error.message


def test_a_goal_without_a_task_type_fails_naming_the_field() -> None:
    document = goal_document()
    del document["task_type"]

    error = failure(document)

    assert error.code == "invalid_goal"
    assert "task_type" in error.message


@pytest.mark.parametrize(
    ("block", "build"),
    [
        ("axis", lambda: goal_document(axes=[{**axis("adherence", 1), "colour": "red"}])),
        (
            "pinned input",
            lambda: goal_document(
                pinned_inputs=[{"node_id": "3", "key": "seed", "value": 1, "colour": "red"}]
            ),
        ),
        (
            "element",
            lambda: goal_document(required_elements=[{"name": "sea", "colour": "red"}]),
        ),
    ],
)
def test_a_nested_block_rejects_an_unknown_key_naming_it(block: str, build: Any) -> None:
    error = failure(build())

    assert error.code == "invalid_goal"
    assert "colour" in error.message


def test_unknown_top_level_keys_are_kept_as_extra_context_in_the_order_written() -> None:
    partition = load(
        goal_document(
            team_notes="ship by friday",
            zeta={"nested": [1, 2]},
            alpha=3,
            prompt="a lighthouse",
        )
    )

    extra = partition.goal.extra_context
    assert list(extra) == ["team_notes", "zeta", "alpha"]
    assert extra == {"team_notes": "ship by friday", "zeta": {"nested": [1, 2]}, "alpha": 3}
    assert partition.goal.prompt == "a lighthouse"


def test_the_same_pin_written_twice_fails_naming_it() -> None:
    pin = {"node_id": "3", "key": "seed", "value": 1}

    error = failure(goal_document(pinned_inputs=[pin, {**pin, "value": 2}]))

    assert error.code == "invalid_goal"
    assert "3" in error.message and "seed" in error.message


def test_an_element_name_used_in_two_lists_fails_naming_it() -> None:
    error = failure(goal_document(required_elements=["sea"], forbidden_elements=["sea"]))

    assert error.code == "invalid_goal"
    assert "sea" in error.message
