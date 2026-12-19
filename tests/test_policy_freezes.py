"""R1: freezes are node and key pairs under `platform_policy.tuning`; a malformed entry fails."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.policy import FreezeEntry, load_policy, parse_policy
from tests.support.checks import fresh_target, set_policy

pytestmark = pytest.mark.usefixtures("isolated_git")


def failure(document: dict[str, Any]) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        parse_policy(document)
    return raised.value


def test_freezes_written_to_the_policy_file_load_back(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "3", "key": "seed"}, {"node_id": 5, "key": "width"}])

    assert load_policy(target).freezes == (
        FreezeEntry(node_id="3", key="seed"),
        FreezeEntry(node_id="5", key="width"),
    )
