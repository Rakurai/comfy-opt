"""A proposal that cannot be read gets feedback before submission that says what is wrong."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.checks import fresh_target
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
