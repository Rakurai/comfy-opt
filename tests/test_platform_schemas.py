"""R2: the schemas optimus validates `manifest.platform_config` and `policy.platform_policy` with.

The policy schema accepts exactly what `parse_policy` accepts for the tuning freezes, so one
definition of a well-formed freeze governs both what optimus loads and what comfy-opt reads.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError


def policy_schema() -> Any:
    from comfy_opt.core.platform_schemas import PlatformPolicy

    return PlatformPolicy


def test_an_unknown_policy_key_is_rejected_so_a_misspelled_block_is_not_silently_ignored() -> None:
    with pytest.raises(ValidationError):
        policy_schema().model_validate({"tunning": {"frozen": []}})
    with pytest.raises(ValidationError):
        policy_schema().model_validate({"tuning": {"frozen": [], "frozn": []}})
