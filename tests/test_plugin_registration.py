"""Equip-agents slice 3, R1 and R2: the plugin registers where Optimus looks for plugins.

Registration is checked through the installed entry-point metadata, which is what a loader
would read.
"""

from __future__ import annotations

from importlib.metadata import entry_points

from clo.models.plugin import DomainPlugin

from tests.support.plugin import make_plugin


def test_the_plugin_is_registered_on_clo_plugins_under_its_plugin_id() -> None:
    [point] = [p for p in entry_points(group="clo.plugins") if p.name == "comfy-opt"]

    loaded = point.load()()

    identity = make_plugin().describe().identity
    assert point.name == identity.plugin
    assert identity.revision
    assert type(loaded).__name__ == "ComfyOptPlugin"
    assert isinstance(loaded, DomainPlugin)
