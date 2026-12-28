"""Equip-agents slice 2, R5 and R6: the plugin satisfies Optimus's contract and `clo` finds it.

The pinned Optimus's loader (`clo.adapters.registry`) resolves a `clo.platforms` entry point by
name and instantiates it. Its `load_adapter` goes on to read adapter attributes only the retired
adapter contract has, so the entry-point step is exercised on its own.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from clo.adapters.registry import _load_entry_point
from clo.models.plugin import DomainPlugin, HookExecution

from tests.support.plugin import make_plugin

ROOT = Path(__file__).parent.parent
ENTRY_POINT = "comfy-opt"


def test_the_plugin_satisfies_the_domain_plugin_contract_without_execute() -> None:
    plugin = make_plugin()

    assert isinstance(plugin, DomainPlugin)
    assert not isinstance(plugin, HookExecution)


def test_the_plugin_is_declared_on_the_clo_platforms_entry_point() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())

    points = project["project"]["entry-points"]["clo.platforms"]

    assert points == {ENTRY_POINT: "comfy_opt.plugin:ComfyOptPlugin"}


def test_clo_s_loader_finds_and_instantiates_the_plugin() -> None:
    loaded = _load_entry_point(ENTRY_POINT)

    assert type(loaded).__name__ == "ComfyOptPlugin"
    assert isinstance(loaded, DomainPlugin)
