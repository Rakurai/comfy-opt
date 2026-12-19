"""Goal loading rejects two elements that map to one output-check name.

A check is named `required.<element>` or `forbidden.<element>`, where each run of characters
outside letters, digits, `_`, `.` and `-` in the element is replaced by one `_`. Only required and
forbidden elements generate checks. Expected names are written out by hand.
"""

from __future__ import annotations

from tests.support.goals import failure, goal_document


def test_two_elements_with_one_check_name_fail_goal_loading_naming_both() -> None:
    error = failure(goal_document(required_elements=["one", "big cat", "two", "big/cat"]))

    assert error.code == "invalid_goal"
    assert error.details["check"] == "required.big_cat"
    assert error.details["elements"] == ["big cat", "big/cat"]
    assert "'big cat'" in error.message and "'big/cat'" in error.message
