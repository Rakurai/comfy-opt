"""Equip-agents slice 2, R4 and R7: each retained responsibility records the gap it fills.

A responsibility is one skill, one connection or one guidance section a role receives. The
records are the single source `describe` and `guidance` derive from, so an entry with no
recorded gap cannot be declared.
"""

from __future__ import annotations

from typing import Any

import pytest
from clo.models.plugin import GuidanceContext

from tests.support.plugin import make_plugin, responsibilities


def _records() -> Any:
    return responsibilities()


PROVIDERS = {"optimus", "agent_runtime", "upstream_tools"}
ROLES = ["proposer", "builder", "evaluator", "executor", "observer"]


def _guidance(role: str, tmp_path: Any) -> str:
    context = GuidanceContext(project_dir=tmp_path, settings={}, operation="change")
    return str(make_plugin().guidance(role, context))


def test_every_responsibility_names_a_provider_and_the_gap_it_leaves() -> None:
    assert _records()
    for record in _records():
        assert record.role in ROLES
        assert record.kind in {"skill", "connection", "guidance"}
        assert record.provider in PROVIDERS, record
        assert record.gap.strip(), record
        assert record.subject.strip(), record


def test_each_record_is_one_distinct_responsibility() -> None:
    keys = [(record.role, record.kind, record.subject) for record in _records()]

    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("role", ROLES)
def test_every_skill_and_connection_a_role_is_equipped_with_has_a_record(role: str) -> None:
    equipment = make_plugin().describe().equipment[role]
    recorded = {
        (record.kind, record.subject) for record in _records() if record.role == role
    }

    assert {("skill", skill) for skill in equipment.skills} <= recorded
    assert {("connection", item.server) for item in equipment.connections} <= recorded


@pytest.mark.parametrize("role", ROLES)
def test_every_recorded_skill_and_connection_is_equipped(role: str) -> None:
    equipment = make_plugin().describe().equipment[role]
    equipped = {("skill", skill) for skill in equipment.skills} | {
        ("connection", item.server) for item in equipment.connections
    }

    for record in _records():
        if record.role == role and record.kind in {"skill", "connection"}:
            assert (record.kind, record.subject) in equipped, record


@pytest.mark.parametrize("role", ROLES)
def test_a_role_has_a_guidance_section_only_for_a_recorded_gap(
    role: str, tmp_path: Any
) -> None:
    guidance = _guidance(role, tmp_path)
    sections = [
        record for record in _records() if record.role == role and record.kind == "guidance"
    ]

    assert guidance.strip()
    assert sections
    for record in sections:
        assert record.text.strip() in guidance, record
