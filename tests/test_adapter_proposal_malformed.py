"""A proposal that cannot be read gets feedback before submission that says what is wrong."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.support.checks import fresh_target, set_input
from tests.support.proposals import commit_parent, objections

pytestmark = pytest.mark.usefixtures("isolated_git")

SECRET = "sk-should-never-travel"


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return fresh_target(tmp_path)


def test_unparseable_workflow_text_is_reported_by_position_and_not_echoed(target: Path) -> None:
    commit_parent(target)
    (target / "workflow.json").write_text(f'{{"3": {SECRET}')

    found = objections(target)

    assert len(found) == 1 and "workflow.json" in found[0] and "line 1 column 7" in found[0]
    assert SECRET not in found[0]


def test_a_node_without_an_inputs_mapping_is_named(target: Path) -> None:
    commit_parent(target)
    (target / "workflow.json").write_text('{"17": {"class_type": "X"}}')

    found = objections(target)

    assert len(found) == 1 and "workflow.json" in found[0]
    assert "node '17' has no inputs mapping" in found[0]


def test_an_unreadable_parent_is_an_objection_not_a_pass(target: Path) -> None:
    from tests.support.adapter import make_adapter
    from tests.support.proposals import check_context

    commit_parent(target)
    shutil.rmtree(target / ".git")

    found = make_adapter().check("diff", check_context(target))

    assert len(found) == 1
    assert "could not be read" in found[0].message


def test_an_invalid_policy_is_an_objection_that_does_not_echo_its_values(target: Path) -> None:
    commit_parent(target)
    set_input(target, "3", cfg=9.5)
    policy = {"tuning": {"frozen": [{"node_id": "3", "key": SECRET, "extra": SECRET}]}}

    found = objections(target, platform_policy=policy)

    assert len(found) == 1 and "policy" in found[0]
    assert SECRET not in found[0]


def test_an_empty_freeze_set_still_permits_an_ordinary_edit(target: Path) -> None:
    commit_parent(target)
    set_input(target, "3", cfg=9.5)

    assert objections(target, platform_policy={"tuning": {"frozen": []}}) == []
