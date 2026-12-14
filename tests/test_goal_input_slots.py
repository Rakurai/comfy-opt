"""R1: the goal declares input slots by name, each tied to a template node."""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.core.goal import InputSlot
from tests.support.goals import failure, goal_document, load, reachable_strings


def slots_of(*slots: dict[str, Any]) -> dict[str, Any]:
    return goal_document(input_slots=list(slots))


def test_a_goal_without_slots_declares_none() -> None:
    partition = load(goal_document())

    assert partition.goal.input_slots == ()
    assert "input_slots" not in partition.goal.extra_context


def test_declared_slots_load_in_order_with_their_nodes() -> None:
    partition = load(
        slots_of({"name": "reference", "node_id": "10"}, {"name": "style", "node_id": "11"})
    )

    assert partition.goal.input_slots == (
        InputSlot(name="reference", node_id="10"),
        InputSlot(name="style", node_id="11"),
    )
    assert partition.goal.extra_context == {}


def test_a_numeric_node_id_reads_as_its_string() -> None:
    partition = load(slots_of({"name": "reference", "node_id": 10}))

    assert partition.goal.input_slots == (InputSlot(name="reference", node_id="10"),)


def test_slots_stay_in_the_non_trusted_half_when_a_sidecar_exists() -> None:
    partition = load(
        slots_of({"name": "reference", "node_id": "10"}),
        {"prompt": "SIDECAR-SECRET-7f3a"},
    )

    assert partition.goal.input_slots == (InputSlot(name="reference", node_id="10"),)
    assert "SIDECAR-SECRET-7f3a" not in reachable_strings(partition.goal)


def test_a_repeated_slot_name_fails_the_load_naming_it() -> None:
    error = failure(
        slots_of({"name": "reference", "node_id": "10"}, {"name": "reference", "node_id": "11"})
    )

    assert error.code == "invalid_goal"
    assert "reference" in error.message
    assert error.details == {"file": "goal.yaml"}


@pytest.mark.parametrize(
    "entry",
    [
        {"name": "reference"},
        {"node_id": "10"},
        {"name": "", "node_id": "10"},
        {"name": "reference", "node_id": ""},
        {"name": "reference", "node_id": "10", "description": "an extra field"},
        {"name": 7, "node_id": "10"},
        "reference",
    ],
    ids=[
        "no node",
        "no name",
        "empty name",
        "empty node",
        "unknown field",
        "name not a string",
        "not a mapping",
    ],
)
def test_a_malformed_slot_fails_the_load_as_an_invalid_goal(entry: Any) -> None:
    error = failure(slots_of(entry))

    assert error.code == "invalid_goal"
    assert error.details == {"file": "goal.yaml"}


def test_slots_must_be_a_list() -> None:
    error = failure(goal_document(input_slots={"name": "reference", "node_id": "10"}))

    assert error.code == "invalid_goal"
    assert "input_slots" in error.message
