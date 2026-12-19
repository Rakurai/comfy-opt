"""The file checks over a project: its workflow, and the freezes that name its inputs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from comfy_opt.core.checks import check_target
from tests.support.checks import fresh_target, rules, set_policy, sole, target_of

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_a_fresh_project_has_no_findings(tmp_path: Path) -> None:
    assert check_target(fresh_target(tmp_path)) == ()


def test_checking_reads_files_and_changes_nothing(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "77", "key": "seed"}])
    before = {p: p.read_bytes() for p in target.rglob("*") if p.is_file() and ".git" not in p.parts}

    check_target(target)

    after = {p: p.read_bytes() for p in target.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert after == before


@pytest.mark.parametrize(
    "content",
    ["{not json", "[]", json.dumps({"3": {"class_type": "KSampler"}})],
    ids=["unparseable", "not an object", "node without inputs"],
)
def test_a_workflow_that_cannot_be_read_is_one_error_naming_the_file(
    tmp_path: Path, content: str
) -> None:
    target = fresh_target(tmp_path)
    (target / "workflow.json").write_text(content)

    finding = sole(check_target(target))

    assert finding.rule == "file_unreadable"
    assert finding.target == target_of("workflow.json")


def test_a_missing_workflow_is_unreadable(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "workflow.json").unlink()

    assert rules(check_target(target)) == ["file_unreadable"]


def test_a_ui_format_workflow_is_refused_and_names_the_converter(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "workflow.json").write_text(json.dumps({"nodes": [], "links": []}))

    finding = sole(check_target(target))

    assert finding.rule == "file_unreadable"
    assert "UI-format" in finding.message and "comfy-opt import" in finding.message


def test_a_freeze_naming_a_node_the_workflow_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "77", "key": "seed"}])

    finding = sole(check_target(target))

    assert finding.rule == "freeze_node_unknown"
    assert finding.target == target_of("clo/policy.yaml", "77", "seed")
    assert "77" in finding.message


def test_a_freeze_naming_a_key_the_node_lacks_is_an_error_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "3", "key": "zzz"}])

    finding = sole(check_target(target))

    assert finding.rule == "freeze_key_unknown"
    assert finding.target == target_of("clo/policy.yaml", "3", "zzz")


def test_a_freeze_naming_a_real_node_and_key_is_not_reported(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "3", "key": "seed"}, {"node_id": "6", "key": "text"}])

    assert check_target(target) == ()


def test_a_malformed_policy_skips_the_freeze_checks_without_a_finding(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "3"}])

    assert check_target(target) == ()
