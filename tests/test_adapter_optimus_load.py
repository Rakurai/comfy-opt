"""R2 and R5: a real optimus install loads what import writes, and import writes no scripts.

These tests use optimus's own loaders (`PluginContext`, `load_adapter`) from the pinned package,
never a stand-in. The adapter's declared schemas validate the manifest's `platform_config` and
the policy's `platform_policy`; what they reject is fixed in the schema or in what import writes.

R5 decision under test: the runner and evaluator are the adapter's in-process modules. The
pinned optimus makes the manifest's `runtime` and `evaluation` optional and reads them only in
its own subprocess adapter, so an imported target carries neither script nor those manifest
entries.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.support.adapter import optimus_context
from tests.support.checks import set_policy
from tests.support.targets import import_t2i, load_yaml


@pytest.fixture
def target(tmp_path: Path, isolated_git: None) -> Path:
    return import_t2i(tmp_path)[0]


def load(target: Path) -> Any:
    from clo.adapters.registry import load_adapter

    context = optimus_context(target)
    return load_adapter(context.manifest, context.policy)


def test_optimus_loads_the_manifest_and_policy_import_writes(target: Path) -> None:
    context = optimus_context(target)

    assert context.manifest.platform == "comfy-opt"
    assert [s.id for s in context.manifest.surface] == ["surfaces", "template"]
    assert context.policy.objective.primary_metric == "weighted_blend"
    assert context.policy.platform_policy == {"tuning": {"frozen": []}}


def test_the_registry_accepts_an_imported_target_under_the_adapters_schemas(target: Path) -> None:
    adapter = load(target)

    assert adapter.platform_config_schema is not None
    assert adapter.platform_policy_schema is not None


def test_the_declared_schemas_are_the_ones_that_validate_the_blocks(target: Path) -> None:
    adapter = load(target)

    assert adapter.platform_policy_schema.model_validate({"tuning": {"frozen": []}})
    assert adapter.platform_config_schema.model_validate({"comfyui_url": "http://gpu:8188"})


def test_a_policy_with_freezes_loads(target: Path) -> None:
    set_policy(target, frozen=[{"node_id": "3", "key": "cfg"}])

    load(target)


def test_a_malformed_freeze_is_rejected_at_load_with_the_policy_named(target: Path) -> None:
    from clo.adapters.registry import AdapterLoadError

    set_policy(target, frozen=[{"node_id": "3"}])

    with pytest.raises(AdapterLoadError, match="platform_policy"):
        load(target)


def test_a_manifest_platform_config_the_schema_rejects_fails_the_load(target: Path) -> None:
    from clo.adapters.registry import AdapterLoadError

    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {"comfyui_urll": "http://gpu:8188"}
    path.write_text(json.dumps(manifest))

    with pytest.raises(AdapterLoadError, match="platform_config"):
        load(target)


def test_a_manifest_platform_config_the_schema_accepts_loads(target: Path) -> None:
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {"comfyui_url": "http://gpu:8188"}
    path.write_text(json.dumps(manifest))

    load(target)


def test_an_imported_target_carries_no_plugin_scripts_and_declares_no_script_contract(
    target: Path,
) -> None:
    manifest = json.loads((target / "clo" / "manifest.json").read_text())

    assert not (target / "clo" / "runner.py").exists()
    assert not (target / "clo" / "evaluator.py").exists()
    assert "runtime" not in manifest
    assert "evaluation" not in manifest


def test_policy_and_manifest_keys_import_writes_are_ones_optimus_models_declare(
    target: Path,
) -> None:
    from clo.models.manifest import Manifest
    from clo.models.policy import Policy

    manifest = json.loads((target / "clo" / "manifest.json").read_text())
    policy = load_yaml(target / "clo" / "policy.yaml")

    assert set(manifest) <= set(Manifest.model_fields)
    assert set(policy) <= set(Policy.model_fields)
