"""R3: the `platform_config.role_endpoints` block and the role runner the adapter returns.

The block names one endpoint per tier and the environment variable that holds its key, so a key
never reaches the manifest. The four primary roles get comfy-opt's runner, which selects the
endpoint by role identity; a role with no tier is refused rather than given a default.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.platform_schemas import PlatformConfig
from tests.support.adapter import make_adapter
from tests.support.optimize import role_endpoints

ROLES = ("experiment_planner", "patch_proposer", "success_evaluator", "failure_evaluator")


def config(**changes: Any) -> dict[str, Any]:
    return {"role_endpoints": {**role_endpoints(), **changes}}


def test_a_config_without_role_endpoints_is_valid_for_runs_that_call_no_model() -> None:
    assert PlatformConfig.model_validate({}).model_dump()["role_endpoints"] is None


def test_a_complete_block_is_accepted() -> None:
    loaded = PlatformConfig.model_validate(config())

    assert loaded.role_endpoints is not None
    assert loaded.role_endpoints.frontier.api_key_env == "TEST_FRONTIER_KEY"
    assert loaded.role_endpoints.local.model == "local-model"


@pytest.mark.parametrize(
    "block",
    [
        {"frontier": role_endpoints()["frontier"]},
        {"local": role_endpoints()["local"]},
        {**role_endpoints(), "other": role_endpoints()["local"]},
        {**role_endpoints(), "frontier": {**role_endpoints()["frontier"], "api_key": "literal"}},
        {**role_endpoints(), "local": {**role_endpoints()["local"], "base_url": ""}},
        {**role_endpoints(), "local": {**role_endpoints()["local"], "model": ""}},
        {**role_endpoints(), "local": {**role_endpoints()["local"], "api_key_env": ""}},
    ],
    ids=[
        "no local tier",
        "no frontier tier",
        "an unknown tier",
        "a literal key",
        "an empty base url",
        "an empty model",
        "an empty key variable name",
    ],
)
def test_a_malformed_block_fails_the_config_load(block: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PlatformConfig.model_validate({"role_endpoints": block})


@pytest.mark.parametrize("role", ROLES)
def test_each_primary_role_gets_comfy_opts_runner_not_optimus_default(role: str) -> None:
    from clo.role_runner import DefaultRoleRunner, RoleRunner

    runner = make_adapter().role_runner(role)

    assert isinstance(runner, RoleRunner)
    assert not isinstance(runner, DefaultRoleRunner)


def test_a_role_with_no_tier_is_refused_rather_than_defaulted() -> None:
    with pytest.raises(ComfyOptError) as raised:
        make_adapter().role_runner("proposer_critic")

    assert raised.value.code == "internal_error"
    assert "proposer_critic" in raised.value.message


@pytest.mark.parametrize(
    "url",
    [
        "http://user:secret@host.example/v1",
        "http://user@host.example/v1",
        "http://:secret@host.example/v1",
    ],
)
def test_a_base_url_with_userinfo_fails_the_config_load(url: str) -> None:
    block = {**role_endpoints(), "local": {**role_endpoints()["local"], "base_url": url}}

    with pytest.raises(ValidationError):
        PlatformConfig.model_validate({"role_endpoints": block})
