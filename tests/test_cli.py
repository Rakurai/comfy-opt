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

import comfy_opt
from comfy_opt.cli import CliDeps, app
from comfy_opt.comfy_client import ComfyUnreachableError
from tests.support.catalogs import t2i_catalog
from tests.support.fakes import Connector, FakeCatalogSource, UnreachableSource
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
        ["import", str(source), str(tmp_path / "experiment"), *extra],
        obj=CliDeps(connect=connector),
    )


def test_version_flag_prints_the_package_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert comfy_opt.__version__ in result.stdout


def test_successful_import_prints_one_bare_json_result_on_stdout(tmp_path: Path) -> None:
    connector = Connector(FakeCatalogSource(t2i_catalog()))

    result = run_import(tmp_path, connector)

    assert result.exit_code == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {"target", "commit", "nodes", "findings", "seed_inputs"}
    assert payload["seed_inputs"] == [{"node_id": "3", "key": "seed"}]
    assert payload["findings"] == []
    assert Path(payload["target"]) == (tmp_path / "experiment").resolve()
    assert len(payload["commit"]) == 40
    assert payload["nodes"] == 7
    assert json.loads((tmp_path / "experiment" / "template.json").read_text()) == load_fixture(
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


def test_unsupported_construct_prints_a_structured_error_naming_the_node(tmp_path: Path) -> None:
    document = load_fixture("t2i_ui.json")
    document["nodes"][1]["type"] = "workflow>PromptPair"
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(document))
    connector = Connector(fail=AssertionError("ComfyUI must not be contacted"))

    error = failure(run_import(tmp_path, connector, source=source))

    assert error["code"] == "unsupported_construct"
    assert error["details"]["node_id"] == "6"
    assert connector.urls == []
    assert not (tmp_path / "experiment").exists()


def test_unreachable_comfyui_prints_a_typed_error_and_creates_nothing(tmp_path: Path) -> None:
    connector = Connector(fail=ComfyUnreachableError("ComfyUI is not reachable"))

    error = failure(run_import(tmp_path, connector))

    assert error["code"] == "comfy_unreachable"
    assert not (tmp_path / "experiment").exists()


def test_node_type_missing_from_the_catalog_prints_the_node(tmp_path: Path) -> None:
    catalog = t2i_catalog()
    without_sampler = catalog.model_copy(
        update={"nodes": {k: v for k, v in catalog.nodes.items() if k != "KSampler"}}
    )

    error = failure(run_import(tmp_path, Connector(FakeCatalogSource(without_sampler))))

    assert error["code"] == "unknown_node_type"
    assert error["details"]["node_type"] == "KSampler"
    assert not (tmp_path / "experiment").exists()


def test_api_format_workflow_is_rejected_without_contacting_comfyui(tmp_path: Path) -> None:
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(load_fixture("t2i_api_expected.json")))
    connector = Connector(fail=AssertionError("ComfyUI must not be contacted"))

    error = failure(run_import(tmp_path, connector, source=source))

    assert error["code"] == "api_format_rejected"
    assert connector.urls == []
    assert not (tmp_path / "experiment").exists()


def test_import_never_prompts(tmp_path: Path) -> None:
    # An existing target is the only case that could tempt a confirmation prompt.
    (tmp_path / "experiment").mkdir()
    (tmp_path / "experiment" / "keep.txt").write_text("mine")

    error = failure(run_import(tmp_path, Connector(FakeCatalogSource(t2i_catalog()))))

    assert error["code"] == "target_exists"


def write_source(tmp_path: Path, document: Any) -> Path:
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(document))
    return source


def test_dangling_link_id_prints_a_structured_error_and_writes_nothing(tmp_path: Path) -> None:
    document = load_fixture("t2i_ui.json")
    document["links"] = [link for link in document["links"] if link[0] != 1]
    source = write_source(tmp_path, document)

    connector = Connector(FakeCatalogSource(t2i_catalog()))

    error = failure(run_import(tmp_path, connector, source=source))

    assert error["code"] == "invalid_workflow"
    assert error["details"]["link_id"] == 1
    assert not (tmp_path / "experiment").exists()


@pytest.mark.parametrize("entry", [[2], None, "x"], ids=["too short", "null", "not a list"])
def test_malformed_links_entry_prints_a_structured_error_and_writes_nothing(
    tmp_path: Path, entry: Any
) -> None:
    document = load_fixture("t2i_ui.json")
    document["links"] = [entry if link[0] == 2 else link for link in document["links"]]
    source = write_source(tmp_path, document)

    connector = Connector(FakeCatalogSource(t2i_catalog()))

    error = failure(run_import(tmp_path, connector, source=source))

    assert error["code"] == "invalid_workflow"
    assert not (tmp_path / "experiment").exists()


def test_an_unexpected_error_prints_a_structured_error_instead_of_a_traceback(
    tmp_path: Path,
) -> None:
    connector = Connector(UnreachableSource(RuntimeError("boom")))

    error = failure(run_import(tmp_path, connector))

    assert error["code"] == "internal_error"
    assert "Traceback" not in error["message"]
    assert not (tmp_path / "experiment").exists()
