"""R1: the platform installs on the reviewed optimus contract through its real loader and CLI.

Everything here uses optimus's own `PluginContext`, `load_adapter`, `check_declarations` and
`clo scaffold-check`, never a stand-in. The adapter's schemas validate `platform_policy` with
the one optional `analyst` block and `platform_config` with no role settings. The scaffold check
inspects the layout and probes ComfyUI without resolving any credential. ComfyUI is a scripted
facade and the analyst a fake endpoint, so nothing leaves the process.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from tests.support.adapter import optimus_context
from tests.support.analyst_endpoint import (
    ANALYST_KEY,
    ANALYST_KEY_ENV,
    analyst_config,
    configure_analyst,
)
from tests.support.checks import set_platform_policy
from tests.support.models import FakeModelSource, ModelConnector, sd15_installed
from tests.support.standalone import set_platform_config
from tests.support.targets import t2i_project

runner = CliRunner()


@pytest.fixture
def target(tmp_path: Path, isolated_git: None) -> Path:
    return t2i_project(tmp_path)


def load(target: Path) -> Any:
    from clo.adapters.registry import load_adapter

    context = optimus_context(target)
    return load_adapter(context.manifest, context.policy)


def scaffold_check(target: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from clo.cli.app import app as clo_app

    import comfy_opt.adapter

    connector = ModelConnector(FakeModelSource(sd15_installed()))
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", connector)
    return runner.invoke(clo_app, ["scaffold-check", "-d", str(target), "-o", "json"])


# The configuration the loader validates


def test_the_optional_analyst_block_loads_through_the_registry(target: Path) -> None:
    set_platform_policy(target, analyst=analyst_config())

    adapter = load(target)

    parsed = adapter.platform_policy_schema.model_validate({"analyst": analyst_config()})
    assert (parsed.analyst.base_url, parsed.analyst.model) == (
        analyst_config()["base_url"],
        analyst_config()["model"],
    )
    assert adapter.platform_policy_schema.model_validate({}).analyst is None


def test_role_endpoints_are_retired_and_refused_at_load_with_the_block_named(
    target: Path,
) -> None:
    from clo.adapters.registry import AdapterLoadError

    set_platform_policy(target, analyst=analyst_config())
    load(target)
    set_platform_config(
        target,
        role_endpoints={"local": {"base_url": "http://x/v1", "model": "m", "api_key_env": "K"}},
    )

    with pytest.raises(AdapterLoadError, match="role_endpoints"):
        load(target)


@pytest.mark.parametrize(
    "damage",
    [
        {"drop": "base_url"},
        {"drop": "model"},
        {"add": {"api_key_env": ANALYST_KEY_ENV}},
        {"add": {"temperature": 0.2}},
    ],
    ids=["no-url", "no-model", "a-key-variable-is-fixed", "stray-key"],
)
def test_an_analyst_block_with_a_missing_field_or_a_stray_key_fails_the_load(
    target: Path, damage: dict[str, Any]
) -> None:
    from clo.adapters.registry import AdapterLoadError

    set_platform_policy(target, analyst=analyst_config())
    load(target)
    block: dict[str, Any] = analyst_config()
    if "drop" in damage:
        del block[damage["drop"]]
    block.update(damage.get("add", {}))
    set_platform_policy(target, analyst=block)

    with pytest.raises(AdapterLoadError, match="analyst"):
        load(target)


# The scaffold check, through `clo scaffold-check`


def test_the_scaffold_check_passes_an_analyst_whose_key_is_unset_and_calls_nothing(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = configure_analyst(target, monkeypatch)
    monkeypatch.delenv(ANALYST_KEY_ENV)

    result = scaffold_check(target, monkeypatch)

    assert json.loads(result.stdout) == {"valid": True, "errors": []}
    assert endpoint.requests == []


def test_the_scaffold_check_never_resolves_the_analyst_key(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = configure_analyst(target, monkeypatch)  # the key is set and declared

    result = scaffold_check(target, monkeypatch)

    assert json.loads(result.stdout) == {"valid": True, "errors": []}
    assert endpoint.requests == []
    assert ANALYST_KEY not in result.stdout + result.stderr
