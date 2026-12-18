"""A proposal that no longer assembles gets feedback before submission, without its content."""

from __future__ import annotations

import datetime
import shutil
from pathlib import Path

import pytest

from tests.support.checks import edit_surface, fresh_target
from tests.support.proposals import commit_parent, freeze, objections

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
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"cfg": 9.5}))
    policy = {"tuning": {"frozen": [{"node_id": "3", "key": SECRET, "extra": SECRET}]}}

    found = objections(target, platform_policy=policy)

    assert len(found) == 1 and "policy" in found[0]
    assert SECRET not in found[0]


def test_untrusted_node_ids_in_a_malformed_surface_are_not_echoed(target: Path) -> None:
    commit_parent(target)
    edit_surface(target, "sampler.yaml", lambda doc: doc.update({SECRET: {"cfg": 1}}))

    found = objections(target)

    assert len(found) == 1 and "surfaces/sampler.yaml" in found[0]
    assert SECRET not in found[0]


def test_a_yaml_date_on_a_frozen_value_is_reported_as_malformed_without_content(
    target: Path,
) -> None:
    freeze(target, ("3", "cfg"))
    commit_parent(target)
    proposed = datetime.date(2026, 1, 2)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"cfg": proposed}))

    found = objections(target)

    assert len(found) == 1
    assert "surfaces/sampler.yaml" in found[0] and "malformed" in found[0]
    assert "2026" not in found[0]


def _cyclic() -> list[object]:
    loop: list[object] = []
    loop.append(loop)
    return loop


@pytest.mark.parametrize("proposed", [float("nan"), float("inf"), _cyclic()], ids=str)
def test_a_surface_value_outside_json_is_reported_as_malformed(
    target: Path, proposed: object
) -> None:
    commit_parent(target)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"cfg": proposed}))

    found = objections(target)

    assert len(found) == 1
    assert "surfaces/sampler.yaml" in found[0] and "malformed" in found[0]


def test_an_empty_freeze_set_still_permits_an_ordinary_edit(target: Path) -> None:
    commit_parent(target)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"cfg": 9.5}))

    assert objections(target, platform_policy={"tuning": {"frozen": []}}) == []
