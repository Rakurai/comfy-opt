"""R2 and R5: a real optimus install loads a project's files, and a project holds no scripts.

These tests use optimus's own loaders (`PluginContext`, `load_adapter`) from the pinned package,
never a stand-in. The adapter's declared schemas validate the manifest's `platform_config` and
the policy's `platform_policy`; what they reject is fixed in the schema.

R5 decision under test: the runner and evaluator are the adapter's in-process modules. The
pinned optimus makes the manifest's `runtime` and `evaluation` optional and reads them only in
its own subprocess adapter, so a project carries neither script nor those manifest
entries.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.support.adapter import optimus_context
from tests.support.checks import set_policy
from tests.support.targets import t2i_project


@pytest.fixture
def target(tmp_path: Path, isolated_git: None) -> Path:
    return t2i_project(tmp_path)


def load(target: Path) -> Any:
    from clo.adapters.registry import load_adapter

    context = optimus_context(target)
    return load_adapter(context.manifest, context.policy)


def test_a_malformed_freeze_is_rejected_at_load_with_the_policy_named(target: Path) -> None:
    from clo.adapters.registry import AdapterLoadError

    set_policy(target, frozen=[{"node_id": "3"}])

    with pytest.raises(AdapterLoadError, match="platform_policy"):
        load(target)
