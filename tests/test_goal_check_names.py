"""E13: goal loading rejects two elements that map to one output-check name.

A check is named `required.<element>` or `forbidden.<element>`, where the element part has each
run of characters outside letters, digits, `_`, `.` and `-` replaced by one `_`. Only required and
forbidden elements generate checks, and the two prefixes keep the lists apart, so a collision is
two elements of the same list. Expected names are written out by hand.
"""

from __future__ import annotations

import pytest

from tests.support.goals import failure, goal_document, load


@pytest.mark.parametrize(
    ("list_name", "names", "colliding", "check"),
    [
        ("required_elements", ["big cat", "big/cat"], ("big cat", "big/cat"), "required.big_cat"),
        ("forbidden_elements", ["a  b", "a b"], ("a  b", "a b"), "forbidden.a_b"),
        ("required_elements", ["x!!y", "x?y"], ("x!!y", "x?y"), "required.x_y"),
        ("required_elements", ["one", "a b", "two", "a/b"], ("a b", "a/b"), "required.a_b"),
    ],
    ids=["slash and space", "run of spaces", "different punctuation", "not adjacent"],
)
def test_two_elements_with_one_check_name_fail_goal_loading_naming_both(
    list_name: str, names: list[str], colliding: tuple[str, str], check: str
) -> None:
    error = failure(goal_document(**{list_name: names}))

    assert error.code == "invalid_goal"
    assert error.details["file"] == "goal.yaml"
    assert error.details["check"] == check
    assert error.details["elements"] == list(colliding)
    for name in colliding:
        assert repr(name) in error.message


@pytest.mark.parametrize(
    "names",
    [["a.b", "a_b", "a-b"], ["Apple", "apple"], ["a b", "a_b c"]],
    ids=["dot, underscore and hyphen are kept", "case is kept", "different words"],
)
def test_elements_whose_check_names_differ_load(names: list[str]) -> None:
    goal = load(goal_document(required_elements=names)).goal

    assert [e.name for e in goal.required_elements] == names


def test_a_required_and_a_forbidden_element_may_share_a_normalized_name() -> None:
    goal = load(goal_document(required_elements=["a b"], forbidden_elements=["a/b"])).goal

    assert [e.name for e in goal.required_elements] == ["a b"]
    assert [e.name for e in goal.forbidden_elements] == ["a/b"]


def test_optional_elements_generate_no_check_so_their_names_never_collide() -> None:
    goal = load(goal_document(optional_elements=["a b", "a/b"], required_elements=["a_b"])).goal

    assert [e.name for e in goal.optional_elements] == ["a b", "a/b"]
