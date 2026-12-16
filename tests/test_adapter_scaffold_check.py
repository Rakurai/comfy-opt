"""R3 and R4: optimus's scaffold check on an imported target, through the adapter.

`adapter.scaffold_check(plugin_dir, manifest)` is the hook optimus's `clo scaffold-check`
calls. It probes ComfyUI through the facade first: with ComfyUI unreachable it returns the one
unreachable error and checks nothing else, so no listing is asked for. Otherwise it reports
every error finding of the file-only checks plus the declared-model-file check, as optimus's
`ValidationError` carrying the finding's rule as `category` and its file as `path`.
Warnings are not scaffold errors. The check never writes to the target.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from tests.support.adapter import make_adapter, optimus_context, tree_snapshot
from tests.support.checks import (
    LONG_TEXT,
    edit_surface,
    set_policy,
    write_goal,
)
from tests.support.models import FakeModelSource, ModelConnector, installed, sd15_installed
from tests.support.targets import git, import_t2i

runner = CliRunner()


@pytest.fixture
def target(tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    return import_t2i(tmp_path)[0]


def check(target: Path, connector: ModelConnector) -> list[Any]:
    adapter = make_adapter(connector)
    return list(adapter.scaffold_check(target, optimus_context(target).manifest))


def reachable(models: Any = None) -> ModelConnector:
    return ModelConnector(FakeModelSource(models if models is not None else sd15_installed()))


def test_a_sound_imported_target_passes(target: Path) -> None:
    assert check(target, reachable()) == []


def test_a_surface_file_naming_a_node_the_template_lacks_is_reported(target: Path) -> None:
    edit_surface(target, "misc.yaml", lambda doc: doc.update({"99": {"x": 1}}))

    [error] = check(target, reachable())

    assert error.category == "surface_node_unknown"
    assert error.path == "surfaces/misc.yaml"
    assert "99" in error.message


def test_a_freeze_naming_a_missing_node_or_key_is_reported(target: Path) -> None:
    set_policy(target, frozen=[{"node_id": "77", "key": "seed"}, {"node_id": "3", "key": "zzz"}])

    errors = check(target, reachable())

    assert sorted(e.category for e in errors) == ["freeze_key_unknown", "freeze_node_unknown"]
    assert {e.path for e in errors} == {"clo/policy.yaml"}


def test_a_primary_metric_naming_no_declared_axis_is_reported(target: Path) -> None:
    set_policy(target, primary_metric="not_an_axis")

    [error] = check(target, reachable())

    assert error.category == "primary_metric_unknown_axis"
    assert "not_an_axis" in error.message


def test_a_declared_model_file_comfyui_lacks_is_reported(target: Path) -> None:
    [error] = check(target, reachable(installed(checkpoints=("other.safetensors",))))

    assert error.category == "model_file_missing"
    assert error.path == "template.json"
    assert "v1-5-pruned-emaonly.safetensors" in error.message


def test_a_finding_that_is_only_a_warning_is_not_a_scaffold_error(target: Path) -> None:
    write_goal(target, notes_and_such=LONG_TEXT)

    assert check(target, reachable()) == []


def test_an_unreadable_goal_file_is_a_scaffold_error_not_a_crash(target: Path) -> None:
    (target / "goal.yaml").write_text("axes: [unclosed\n")

    errors = check(target, reachable())

    assert [e.category for e in errors] == ["goal_invalid"]


def test_the_check_asks_the_url_from_config_then_environment_then_the_default(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    default = reachable()
    check(target, default)
    monkeypatch.setenv("COMFYUI_URL", "http://env:8188")
    from_env = reachable()
    check(target, from_env)
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = {"comfyui_url": "http://config:8188"}
    path.write_text(json.dumps(manifest))
    from_config = reachable()
    check(target, from_config)

    assert default.urls == ["http://localhost:8188"]
    assert from_env.urls == ["http://env:8188"]
    assert from_config.urls == ["http://config:8188"]


def test_unreachable_comfyui_is_the_one_error_and_nothing_else_is_checked(target: Path) -> None:
    edit_surface(target, "misc.yaml", lambda doc: doc.update({"99": {"x": 1}}))
    source = FakeModelSource(down=ComfyUnreachableError("get_system_stats call failed"))

    [error] = check(target, ModelConnector(source))

    assert error.category == "comfy_unreachable"
    assert "unreachable" in error.message.lower()
    assert "localhost:8188" in error.message
    assert (source.probed, source.listed) == (1, 0)


def test_a_connection_that_fails_to_open_is_the_same_unreachable_error(target: Path) -> None:
    connector = ModelConnector(fail=ComfyUnreachableError("npx not found"))

    [error] = check(target, connector)

    assert error.category == "comfy_unreachable"


def test_a_listing_that_cannot_be_decided_is_an_error_not_a_pass_or_a_missing_model(
    target: Path,
) -> None:
    unclear = ComfyOptError(
        "comfy_response_unrecognized", "list_local_models answered with a partial listing"
    )

    source = FakeModelSource(listing_error=unclear)

    [error] = check(target, ModelConnector(source))

    assert error.category == "comfy_response_unrecognized"
    assert (source.probed, source.listed) == (1, 1)


def test_the_check_changes_nothing_in_the_target_when_it_passes_fails_or_cannot_connect(
    target: Path,
) -> None:
    edit_surface(target, "misc.yaml", lambda doc: doc.update({"99": {"x": 1}}))
    before = tree_snapshot(target)
    status = git(target, "status", "--porcelain")

    check(target, reachable())
    check(target, reachable(installed()))
    check(target, ModelConnector(FakeModelSource(down=ComfyUnreachableError("down"))))

    assert tree_snapshot(target) == before
    assert git(target, "status", "--porcelain") == status


def test_clo_scaffold_check_reports_the_finding_through_optimus(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from clo.cli.app import app as clo_app

    import comfy_opt.adapter

    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", reachable())
    edit_surface(target, "misc.yaml", lambda doc: doc.update({"99": {"x": 1}}))

    result = runner.invoke(clo_app, ["scaffold-check", "-d", str(target), "-o", "json"])

    payload = json.loads(result.stdout)
    assert payload["valid"] is False
    assert any("surfaces/misc.yaml" in e and "99" in e for e in payload["errors"])


def test_clo_scaffold_check_passes_a_sound_target_and_names_unreachable_comfyui(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from clo.cli.app import app as clo_app

    import comfy_opt.adapter

    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", reachable())
    sound = runner.invoke(clo_app, ["scaffold-check", "-d", str(target), "-o", "json"])
    assert json.loads(sound.stdout) == {"valid": True, "errors": []}

    down = ModelConnector(fail=ComfyUnreachableError("connection refused"))
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", down)
    failed = runner.invoke(clo_app, ["scaffold-check", "-d", str(target)])

    assert failed.exit_code == 1
    assert "unreachable" in failed.output.lower()
