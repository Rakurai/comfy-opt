"""Equip-agents slice 2, R4: the role instructions the equipment leaves a gap for.

Prose is not asserted beyond the load-bearing names and anchors a role cannot do without; the
wording is validated in the live proof.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import GuidanceContext
from pydantic import ValidationError

from tests.support.plugin import make_plugin

ROLES = ["proposer", "builder", "evaluator", "executor", "observer"]
FROZEN = {"frozen": [{"node_id": 17, "key": "noise_seed"}]}


def _guidance(role: str, project: Path, **settings: Any) -> str:
    context = GuidanceContext(project_dir=project, settings=settings, operation="change")
    return str(make_plugin().guidance(role, context))


@pytest.mark.parametrize("role", ROLES)
def test_every_role_receives_instructions(role: str, tmp_path: Path) -> None:
    assert _guidance(role, tmp_path).strip()


def test_the_builder_is_told_how_to_edit_validate_and_upload_images(tmp_path: Path) -> None:
    text = _guidance("builder", tmp_path)

    assert "create_workflow" in text
    assert "upload_image" in text
    assert "filename" in text


def test_the_executor_is_told_to_name_the_job_when_stopping_it(tmp_path: Path) -> None:
    """Without a `prompt_id` the pinned server's cancel interrupts whatever is running."""
    assert "prompt_id" in _guidance("executor", tmp_path)


def test_the_executor_is_told_to_report_requested_and_realized_samples(tmp_path: Path) -> None:
    text = _guidance("executor", tmp_path).lower()

    assert "requested" in text
    assert "realized" in text


def test_the_observer_gets_the_five_rating_anchors_and_their_bounds(tmp_path: Path) -> None:
    text = _guidance("observer", tmp_path).lower()

    for anchor in ("absent", "weak", "partial", "strong", "full"):
        assert anchor in text
    assert "0.00" in text
    assert "1.00" in text


@pytest.mark.parametrize("role", ["builder", "executor"])
def test_the_roles_that_touch_the_workflow_are_told_which_inputs_are_frozen(
    role: str, tmp_path: Path
) -> None:
    text = _guidance(role, tmp_path, **FROZEN)

    assert "17" in text
    assert "noise_seed" in text


def test_instructions_do_not_name_frozen_inputs_that_were_not_configured(tmp_path: Path) -> None:
    assert "noise_seed" not in _guidance("builder", tmp_path)


def test_invalid_domain_settings_are_refused_by_field_name(tmp_path: Path) -> None:
    with pytest.raises(ValidationError) as refused:
        _guidance("builder", tmp_path, frozenn=[])

    assert [error["loc"] for error in refused.value.errors()] == [("frozenn",)]
