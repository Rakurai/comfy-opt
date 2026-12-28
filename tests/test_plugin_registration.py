"""Equip-agents slice 3, R1 and R2: the plugin satisfies Optimus's contract and registers where
Optimus looks for plugins.

Optimus's source at the pinned commit has no `clo.plugins` loader, so registration is checked
through the installed entry-point metadata, which is what a loader would read.
"""

from __future__ import annotations

import tomllib
from importlib.metadata import entry_points
from pathlib import Path

from clo.models.plugin import DomainPlugin, HookExecution

from tests.support.plugin import make_plugin

ROOT = Path(__file__).parent.parent
OPTIMUS_PIN = "b89afe8f7405dd0c1fde7a7790b46cb599a5a764"


def test_the_plugin_satisfies_the_domain_plugin_contract_without_execute() -> None:
    plugin = make_plugin()

    assert isinstance(plugin, DomainPlugin)
    assert not isinstance(plugin, HookExecution)


def test_the_plugin_is_registered_on_clo_plugins_under_its_plugin_id() -> None:
    [point] = [p for p in entry_points(group="clo.plugins") if p.name == "comfy-opt"]

    loaded = point.load()()

    assert point.name == make_plugin().describe().identity.plugin
    assert type(loaded).__name__ == "ComfyOptPlugin"
    assert isinstance(loaded, DomainPlugin)


def test_the_plugin_is_no_longer_registered_on_clo_platforms() -> None:
    assert [p for p in entry_points(group="clo.platforms") if p.name == "comfy-opt"] == []


def test_the_optimus_pin_is_the_commit_that_defines_the_plugin_contract() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert project["tool"]["uv"]["sources"]["clo"]["rev"] == OPTIMUS_PIN
