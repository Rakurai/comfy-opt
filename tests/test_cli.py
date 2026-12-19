"""R6 and the import command's end of R1, R4 and R5: the machine-facing CLI contract.

Stdout carries only the bare JSON result. A failure puts `{code, message, details}` on stderr,
nothing on stdout, and exits non-zero. Tests inject a fake catalog source through `CliDeps`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner, Result

from comfy_opt.cli import CliDeps, app
from tests.support.catalogs import t2i_catalog
from tests.support.fakes import Connector, FakeCatalogSource
from tests.support.ui import FIXTURES, load_fixture

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated_git_and_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    monkeypatch.delenv("COMFYUI_URL", raising=False)


def run_import(
    tmp_path: Path, connector: Connector, *extra: str, source: Path | None = None
) -> Result:
    source = source or tmp_path / "workflow.json"
    if not source.exists():
        source.write_bytes((FIXTURES / "t2i_ui.json").read_bytes())
    return runner.invoke(
        app,
        ["import", str(source), "--output", str(tmp_path / "api.json"), *extra],
        obj=CliDeps(connect=connector),
    )


def test_successful_import_prints_one_bare_json_result_on_stdout(tmp_path: Path) -> None:
    connector = Connector(FakeCatalogSource(t2i_catalog()))

    result = run_import(tmp_path, connector)

    assert result.exit_code == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {"target", "nodes"}
    assert Path(payload["target"]) == (tmp_path / "api.json").resolve()
    assert payload["nodes"] == 7
    assert json.loads((tmp_path / "api.json").read_text()) == load_fixture(
        "t2i_api_expected.json"
    )


def test_comfyui_address_comes_from_the_option_then_the_environment_then_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog_source = FakeCatalogSource(t2i_catalog())
    connectors = {name: Connector(catalog_source) for name in ("default", "env", "option")}
    for name in connectors:
        (tmp_path / name).mkdir()

    run_import(tmp_path / "default", connectors["default"])
    monkeypatch.setenv("COMFYUI_URL", "http://env-host:9000")
    run_import(tmp_path / "env", connectors["env"])
    run_import(tmp_path / "option", connectors["option"], "--comfyui-url", "http://flag-host:1234")

    assert connectors["default"].urls == ["http://localhost:8188"]
    assert connectors["env"].urls == ["http://env-host:9000"]
    assert connectors["option"].urls == ["http://flag-host:1234"]


def failure(result: Result) -> dict[str, Any]:
    assert result.exit_code != 0
    assert result.stdout == ""
    error: dict[str, Any] = json.loads(result.stderr)
    assert set(error) == {"code", "message", "details"}
    assert isinstance(error["message"], str) and error["message"]
    return error


def test_api_format_workflow_is_rejected_without_contacting_comfyui(tmp_path: Path) -> None:
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(load_fixture("t2i_api_expected.json")))
    connector = Connector(fail=AssertionError("ComfyUI must not be contacted"))

    error = failure(run_import(tmp_path, connector, source=source))

    assert error["code"] == "api_format_rejected"
    assert connector.urls == []
    assert not (tmp_path / "api.json").exists()


def write_source(tmp_path: Path, document: Any) -> Path:
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(document))
    return source
