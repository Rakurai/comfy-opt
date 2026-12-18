"""A proposal that no longer assembles gets feedback before submission, without its content."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.checks import edit_surface, fresh_target
from tests.support.proposals import commit_parent, objections

pytestmark = pytest.mark.usefixtures("isolated_git")

SECRET = "sk-should-never-travel"


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return fresh_target(tmp_path)


def test_a_surface_naming_a_missing_node_is_reported_by_file_without_content(
    target: Path,
) -> None:
    commit_parent(target)
    edit_surface(target, "sampler.yaml", lambda doc: doc.update({"999": {"cfg": SECRET}}))

    found = objections(target)

    assert len(found) == 1
    assert "surfaces/sampler.yaml" in found[0] and "malformed" in found[0]
    assert SECRET not in found[0]


def test_unparseable_template_text_is_not_echoed(target: Path) -> None:
    commit_parent(target)
    (target / "template.json").write_text(f'{{"3": {SECRET}')

    found = objections(target)

    assert len(found) == 1 and "template.json" in found[0]
    assert SECRET not in found[0]
