"""R4 to R6: the sidecar opts into trust, confidential content moves to the trusted half, and the
non-trusted half is built without any path from trusted values.

Values the sidecar holds carry `SECRET`; values goal.yaml writes for the same fields carry `HELD`.
Neither may appear in the non-trusted half. Values that stay in goal.yaml carry `OPEN`.
"""

from __future__ import annotations

import pickle
from typing import Any, get_args, get_origin

import pytest
from pydantic import BaseModel, ValidationError

from comfy_opt.core.goal import Goal, GoalPartition, TrustedGoal
from tests.support.goals import axis, failure, goal_document, load, reachable, reachable_strings

FORBIDDEN_IN_NON_TRUSTED = ("SECRET", "HELD")


def sidecar(tag: str = "A") -> dict[str, Any]:
    """A sidecar holding every kind of confidential content; `tag` varies only the values."""
    return {
        "prompt": f"SECRET prompt {tag}",
        "negative_prompt": f"SECRET negative {tag}",
        "style_targets": [f"SECRET style {tag}"],
        "notes": f"SECRET notes {tag}",
        "axis_descriptions": {"adherence": f"SECRET adherence {tag}"},
        "element_descriptions": {"sea": f"SECRET sea {tag}"},
        "trusted_variables": {"brand": f"SECRET brand {tag}"},
        "pinned_input_values": {"3": {"seed": f"SECRET seed {tag}"}},
    }


def goal_writing_held_fields() -> dict[str, Any]:
    """A goal.yaml that also writes its own value for every field `sidecar()` holds."""
    return goal_document(
        axes=[
            axis("adherence", 3, "HELD adherence"),
            axis("realism", 1, "OPEN realism description"),
            axis("composition", 1, "OPEN composition description"),
        ],
        prompt="HELD prompt",
        negative_prompt="HELD negative",
        style_targets=["HELD style"],
        notes="HELD notes",
        required_elements=[{"name": "sea", "description": "HELD sea"}, "lighthouse"],
        pinned_inputs=[
            {"node_id": "3", "key": "seed", "trusted": True},
            {"node_id": "3", "key": "cfg", "value": 7},
        ],
        team_context="OPEN context",
    )


def assert_nothing_confidential(value: object) -> None:
    for text in reachable_strings(value):
        assert not any(marker in text for marker in FORBIDDEN_IN_NON_TRUSTED), text


def test_without_a_sidecar_there_is_no_trusted_half_and_goal_yaml_loads_whole() -> None:
    partition = load(goal_writing_held_fields())

    assert partition.trusted is None
    goal = partition.goal
    assert goal.prompt == "HELD prompt"
    assert goal.negative_prompt == "HELD negative"
    assert goal.notes == "HELD notes"
    assert goal.style_targets == ("HELD style",)
    assert goal.axes[0].description == "HELD adherence"
    assert goal.required_elements[0].description == "HELD sea"


def test_with_a_sidecar_the_non_trusted_half_keeps_structure_and_drops_content() -> None:
    goal = load(goal_writing_held_fields(), sidecar()).goal

    assert [a.name for a in goal.axes] == ["adherence", "realism", "composition"]
    assert [a.weight for a in goal.axes] == pytest.approx([0.6, 0.2, 0.2])
    assert goal.axes[0].description is None
    assert goal.prompt is None
    assert goal.negative_prompt is None
    assert goal.notes is None
    assert goal.style_targets == ()
    assert [(e.name, e.description) for e in goal.required_elements] == [
        ("sea", None),
        ("lighthouse", None),
    ]
    assert goal.extra_context == {"team_context": "OPEN context"}
    assert_nothing_confidential(goal)


def test_with_a_sidecar_the_trusted_half_holds_the_sidecar_values() -> None:
    trusted = load(goal_writing_held_fields(), sidecar()).trusted

    assert trusted is not None
    assert trusted.prompt == "SECRET prompt A"
    assert trusted.negative_prompt == "SECRET negative A"
    assert trusted.style_targets == ("SECRET style A",)
    assert trusted.notes == "SECRET notes A"
    assert trusted.axis_descriptions == {"adherence": "SECRET adherence A"}
    assert trusted.element_descriptions == {"sea": "SECRET sea A"}
    assert trusted.variables == {"brand": "SECRET brand A"}
    assert trusted.pinned_input_values == {"3": {"seed": "SECRET seed A"}}


def test_an_axis_whose_description_moved_to_the_sidecar_keeps_its_name_and_weight() -> None:
    document = goal_document(axes=[axis("adherence", 3, "HELD"), axis("realism", 1, "OPEN")])

    partition = load(document, {"axis_descriptions": {"adherence": "SECRET"}})

    adherence, realism = partition.goal.axes
    assert (adherence.name, adherence.weight, adherence.description) == ("adherence", 0.75, None)
    assert (realism.name, realism.description) == ("realism", "OPEN")
    assert partition.trusted is not None
    assert partition.trusted.axis_descriptions == {"adherence": "SECRET"}


def test_an_axis_described_only_in_the_sidecar_needs_no_description_in_goal_yaml() -> None:
    undescribed = {"name": "adherence", "weight": 1}

    partition = load(
        goal_document(axes=[undescribed]), {"axis_descriptions": {"adherence": "SECRET"}}
    )

    assert partition.goal.axes[0].description is None
    assert partition.trusted is not None
    assert partition.trusted.axis_descriptions == {"adherence": "SECRET"}


def test_the_sidecar_holds_only_what_it_names_and_the_rest_of_goal_yaml_stays_non_trusted() -> None:
    document = goal_document(
        prompt="HELD prompt", negative_prompt="OPEN negative", notes="OPEN notes",
        style_targets=["OPEN style"],
    )

    partition = load(document, {"prompt": "SECRET prompt"})

    goal = partition.goal
    assert goal.prompt is None
    assert goal.negative_prompt == "OPEN negative"
    assert goal.notes == "OPEN notes"
    assert goal.style_targets == ("OPEN style",)
    assert partition.trusted is not None
    assert partition.trusted.prompt == "SECRET prompt"
    assert partition.trusted.negative_prompt is None
    assert partition.trusted.notes is None


def test_a_field_in_both_files_takes_the_sidecar_value_and_appears_only_in_the_trusted_half() -> (
    None
):
    partition = load(goal_document(prompt="HELD prompt"), {"prompt": "SECRET prompt"})

    assert partition.trusted is not None
    assert partition.trusted.prompt == "SECRET prompt"
    assert partition.goal.prompt is None
    assert_nothing_confidential(partition.goal)


def test_a_trusted_pinned_input_keeps_its_structure_and_withholds_its_value() -> None:
    partition = load(goal_writing_held_fields(), sidecar())

    seed, cfg = partition.goal.pinned_inputs
    assert (seed.node_id, seed.key, seed.trusted, seed.value) == ("3", "seed", True, None)
    assert (cfg.node_id, cfg.key, cfg.trusted, cfg.value) == ("3", "cfg", False, 7)
    assert partition.trusted is not None
    assert partition.trusted.pinned_input_values == {"3": {"seed": "SECRET seed A"}}


def test_a_pinned_input_the_sidecar_supplies_a_value_for_is_withheld_even_if_unflagged() -> None:
    document = goal_document(pinned_inputs=[{"node_id": "3", "key": "seed", "value": "HELD"}])

    partition = load(document, {"pinned_input_values": {"3": {"seed": "SECRET"}}})

    pin = partition.goal.pinned_inputs[0]
    assert (pin.node_id, pin.key, pin.value) == ("3", "seed", None)
    assert partition.trusted is not None
    assert partition.trusted.pinned_input_values == {"3": {"seed": "SECRET"}}


def test_a_pin_flagged_trusted_without_a_value_in_the_sidecar_fails_naming_it() -> None:
    document = goal_document(pinned_inputs=[{"node_id": "3", "key": "seed", "trusted": True}])

    error = failure(document, {"prompt": "SECRET"})

    assert error.code == "invalid_sidecar"
    assert error.details["file"] == "goal.trusted.yaml"
    assert "seed" in error.message


def test_a_pin_without_a_value_and_without_trust_fails_naming_it() -> None:
    error = failure(goal_document(pinned_inputs=[{"node_id": "3", "key": "seed"}]))

    assert error.code == "invalid_goal"
    assert "seed" in error.message


@pytest.mark.parametrize(
    ("sidecar_document", "named"),
    [
        ({"promt": "SECRET typo"}, "promt"),
        ({"axis_descriptions": {"no_such_axis": "SECRET"}}, "no_such_axis"),
        ({"element_descriptions": {"no_such_element": "SECRET"}}, "no_such_element"),
        ({"pinned_input_values": {"9": {"seed": "SECRET"}}}, "9"),
    ],
)
def test_a_sidecar_entry_that_matches_nothing_in_the_goal_fails_naming_it(
    sidecar_document: dict[str, Any], named: str
) -> None:
    error = failure(goal_writing_held_fields(), sidecar_document)

    assert error.code == "invalid_sidecar"
    assert error.details["file"] == "goal.trusted.yaml"
    assert named in error.message
    assert "SECRET" not in error.message


def test_a_sidecar_that_is_present_but_empty_still_opts_into_trust() -> None:
    document = goal_document(prompt="OPEN prompt")

    partition = load(document, {})

    assert partition.trusted is not None
    assert partition.goal.prompt == "OPEN prompt"


def test_confidential_values_are_unreachable_from_the_non_trusted_half() -> None:
    partition = load(goal_writing_held_fields(), sidecar())

    assert_nothing_confidential(partition.goal)
    assert not any(isinstance(o, TrustedGoal | GoalPartition) for o in reachable(partition.goal))
    for rendering in (
        repr(partition.goal),
        str(partition.goal),
        partition.goal.model_dump_json(),
        repr(partition.goal.model_dump()),
        repr(pickle.dumps(partition.goal)),
    ):
        assert not any(marker in rendering for marker in FORBIDDEN_IN_NON_TRUSTED)


def test_the_non_trusted_half_does_not_depend_on_the_trusted_values() -> None:
    """Noninterference: a build that never read the sidecar's values cannot vary with them."""
    first = load(goal_writing_held_fields(), sidecar("A"))
    second = load(goal_writing_held_fields(), sidecar("completely different B"))

    assert first.goal == second.goal
    assert first.goal.model_dump_json() == second.goal.model_dump_json()
    assert first.trusted != second.trusted


def test_the_non_trusted_half_does_not_depend_on_goal_yaml_values_the_sidecar_supersedes() -> None:
    held = goal_writing_held_fields()
    other = goal_writing_held_fields()
    other["prompt"] = "HELD something else"
    other["axes"][0]["description"] = "HELD another description"

    assert load(held, sidecar()).goal == load(other, sidecar()).goal


def model_classes_reachable_from(model: type[BaseModel]) -> set[type[BaseModel]]:
    """Every model class named anywhere in `model`'s field annotations, transitively."""
    found: set[type[BaseModel]] = set()
    pending = [model]
    while pending:
        current = pending.pop()
        if current in found:
            continue
        found.add(current)
        for field in current.model_fields.values():
            pending.extend(models_in(field.annotation))
    return found


def models_in(annotation: object) -> list[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    return [m for arg in get_args(annotation) for m in models_in(arg)] + (
        models_in(get_origin(annotation)) if get_origin(annotation) else []
    )


def test_the_non_trusted_type_has_no_field_that_can_hold_a_trusted_type() -> None:
    reachable_models = model_classes_reachable_from(Goal)

    assert TrustedGoal not in reachable_models
    assert GoalPartition not in reachable_models
    assert not issubclass(Goal, TrustedGoal)
    assert not issubclass(TrustedGoal, Goal)


def test_both_halves_are_immutable() -> None:
    partition = load(goal_writing_held_fields(), sidecar())

    with pytest.raises(ValidationError):
        partition.goal.prompt = "changed"  # type: ignore[misc]
    assert partition.trusted is not None
    with pytest.raises(ValidationError):
        partition.trusted.prompt = "changed"  # type: ignore[misc]
