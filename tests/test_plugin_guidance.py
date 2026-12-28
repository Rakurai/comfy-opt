"""Equip-agents slice 2, R4 and slice 3, R5: the role instructions the equipment leaves a gap for.

Prose is not asserted beyond the project-specific constraints a role cannot infer; the wording
is validated in the live proof.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import GuidanceContext

from tests.support.plugin import make_plugin

FROZEN = {"frozen": [{"node_id": 17, "key": "noise_seed"}]}


def _guidance(role: str, project: Path, **settings: Any) -> str:
    context = GuidanceContext(project_dir=project, settings=settings, operation="change")
    return str(make_plugin().guidance(role, context))


@pytest.mark.parametrize("role", ["builder", "executor"])
def test_the_roles_that_touch_the_workflow_are_told_which_inputs_are_frozen(
    role: str, tmp_path: Path
) -> None:
    text = _guidance(role, tmp_path, **FROZEN)

    assert "17" in text
    assert "noise_seed" in text
