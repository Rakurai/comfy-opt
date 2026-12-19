"""The file checks over a project: its workflow, and the freezes that name its inputs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from comfy_opt.core.checks import check_target
from tests.support.checks import fresh_target, set_policy, sole, target_of

pytestmark = pytest.mark.usefixtures("isolated_git")


@pytest.mark.parametrize(
    "content",
    ["{not json", json.dumps({"3": {"class_type": "KSampler"}})],
    ids=["unparseable", "node without inputs"],
)
def test_a_workflow_that_cannot_be_read_is_one_error_naming_the_file(
    tmp_path: Path, content: str
) -> None:
    target = fresh_target(tmp_path)
    (target / "workflow.json").write_text(content)

    finding = sole(check_target(target))

    assert finding.rule == "file_unreadable"
    assert finding.target == target_of("workflow.json")


def test_a_freeze_naming_a_node_the_workflow_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "77", "key": "seed"}])

    finding = sole(check_target(target))

    assert finding.rule == "freeze_node_unknown"
    assert finding.target == target_of("clo/policy.yaml", "77", "seed")
    assert "77" in finding.message
