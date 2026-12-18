"""Goal loading rejects two elements that map to one output-check name.

A check is named `required.<element>` or `forbidden.<element>`, where each run of characters
outside letters, digits, `_`, `.` and `-` in the element is replaced by one `_`. Only required and
forbidden elements generate checks. Expected names are written out by hand.
"""

from __future__ import annotations

from tests.support.goals import failure, goal_document, load


def test_two_elements_with_one_check_name_fail_goal_loading_naming_both() -> None:
    error = failure(goal_document(required_elements=["one", "big cat", "two", "big/cat"]))

    assert error.code == "invalid_goal"
    assert error.details["check"] == "required.big_cat"
    assert error.details["elements"] == ["big cat", "big/cat"]
    assert "'big cat'" in error.message and "'big/cat'" in error.message


def test_elements_whose_check_names_differ_or_that_generate_no_check_load() -> None:
    goal = load(
        goal_document(
            required_elements=["a.b", "a_b", "Apple", "apple", "a b c"],
            forbidden_elements=["a/b"],
            optional_elements=["x y", "x/y"],
        )
    )

    assert len(goal.required_elements) == 5
    assert [e.name for e in goal.optional_elements] == ["x y", "x/y"]
