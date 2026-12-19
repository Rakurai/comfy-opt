"""R2 and R3: each recipient receives only the values its manifest declares, with synthetic values.

Optimus reads declared names from its own environment and hands each recipient a copy in
`ExecutionConfig.env`: the runner the ComfyUI address and the standalone run id, the evaluator the
analyst key. The adapter reads nothing else from the ambient environment. The processes the
plugin starts (`git` and the ComfyUI MCP server's `npx`) are real children here, started through
recording stand-ins on `PATH`, and none of them may see an optimizer credential or the analyst key.
ComfyUI is a scripted facade and the analyst a fake endpoint, so nothing leaves the process.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from comfy_opt.cli import CliDeps
from comfy_opt.cli import app as comfy_opt_app
from tests.support.analyst_endpoint import (
    ANALYST_KEY,
    ANALYST_KEY_ENV,
    configure_analyst,
)
from tests.support.catalogs import t2i_catalog
from tests.support.checks import fresh_target
from tests.support.children import (
    OPTIMIZER_ENV,
    OPTIMIZER_KEYS,
    VALUE_IN,
    install_recording_programs,
    recorded,
)
from tests.support.engine import approved
from tests.support.fakes import Connector, FakeCatalogSource
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, use
from tests.support.ui import FIXTURES

pytestmark = pytest.mark.usefixtures("isolated_git")

DECLARED_URL = "http://declared.example:8188"
AMBIENT = ("COMFYUI_URL", "COMFY_OPT_RUN_ID", ANALYST_KEY_ENV)
CREDENTIALS = {**OPTIMIZER_KEYS, ANALYST_KEY_ENV: ANALYST_KEY}


@dataclass
class Seen:
    """The `env` of each context optimus handed the adapter."""

    runner: list[dict[str, str]] = field(default_factory=list)
    evaluator: list[dict[str, str]] = field(default_factory=list)


def spy_on_environments(monkeypatch: pytest.MonkeyPatch) -> Seen:
    from comfy_opt.adapter import ComfyOptPlatformAdapter

    seen = Seen()
    run: Any = ComfyOptPlatformAdapter.run
    score: Any = ComfyOptPlatformAdapter.evaluate

    def spying_run(self: Any, plugin_dir: Any, manifest: Any, config: Any) -> Any:
        seen.runner.append(dict(config.env))
        return run(self, plugin_dir, manifest, config)

    def spying_evaluate(self: Any, output: Any, plugin_dir: Any, manifest: Any, config: Any) -> Any:
        seen.evaluator.append(dict(config.env))
        return score(self, output, plugin_dir, manifest, config)

    monkeypatch.setattr(ComfyOptPlatformAdapter, "run", spying_run)
    monkeypatch.setattr(ComfyOptPlatformAdapter, "evaluate", spying_evaluate)
    return seen


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in AMBIENT:
        monkeypatch.delenv(name, raising=False)
    return fresh_target(tmp_path)


def drop_declarations(target: Path) -> None:
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest.pop("secrets", None)
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def runs_of(target: Path) -> list[str]:
    root = target / "output" / "evaluations"
    return sorted(p.name for p in root.iterdir()) if root.exists() else []


# What each recipient is given


def test_the_runner_gets_the_address_and_run_id_and_the_evaluator_only_the_analyst_key(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_URL", DECLARED_URL)
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "env-run")
    monkeypatch.setenv("SOME_AMBIENT_VARIABLE", "ambient")
    monkeypatch.setenv("ANTHROPIC_API_KEY", OPTIMIZER_KEYS["ANTHROPIC_API_KEY"])
    connector = use(monkeypatch, FakeRunSource())
    endpoint = configure_analyst(target, monkeypatch)
    seen = spy_on_environments(monkeypatch)

    result = evaluate(target)

    assert result.exit_code == 0, result.output
    assert seen.runner == [{"COMFYUI_URL": DECLARED_URL, "COMFY_OPT_RUN_ID": "env-run"}]
    assert seen.evaluator == [{ANALYST_KEY_ENV: ANALYST_KEY}]
    assert connector.urls == [DECLARED_URL, DECLARED_URL]  # prepared, then run
    assert runs_of(target) == ["env-run"]
    assert {h["authorization"] for h in endpoint.headers} == {f"Bearer {ANALYST_KEY}"}


def test_an_address_and_run_id_no_declaration_names_are_not_read_from_the_environment(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drop_declarations(target)
    monkeypatch.setenv("COMFYUI_URL", DECLARED_URL)
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "env-run")
    connector = use(monkeypatch, FakeRunSource())
    seen = spy_on_environments(monkeypatch)

    result = evaluate(target)

    assert result.exit_code == 0, result.output
    assert seen.runner == [{}]
    assert connector.urls == ["http://localhost:8188"] * 2  # prepared, then run
    [minted] = runs_of(target)
    assert minted != "env-run"


def test_an_analyst_key_no_declaration_names_is_not_read_from_the_environment(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, FakeRunSource())
    endpoint = configure_analyst(target, monkeypatch)
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["secrets"]["evaluator"] = {"required": [], "optional": []}
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "keyless")

    result = evaluate(target)

    assert result.exit_code == 0, result.output
    assert endpoint.requests == []
    evaluation = json.loads(result.stdout)
    assert evaluation["judgment"] == "unjudged"
    skipped = evaluation["details"]["analyst_skipped"]
    assert skipped == {"reason": "analyst_key_missing", "variable": ANALYST_KEY_ENV}
    assert ANALYST_KEY not in result.stdout + result.stderr


# The processes the plugin starts


def plant_credentials(monkeypatch: pytest.MonkeyPatch, target: Path) -> None:
    """Every credential a child must not see is in the ambient environment: the optimizer's by
    the SDK's names and by the policy's own, and the analyst's key, which no child of the runner
    needs."""
    policy = target / "clo" / "policy.yaml"
    document = yaml.safe_load(policy.read_text())
    document["optimizer"] = {"api_key_env": OPTIMIZER_ENV}
    policy.write_text(yaml.safe_dump(document, sort_keys=False))
    for name, value in OPTIMIZER_KEYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv(ANALYST_KEY_ENV, ANALYST_KEY)


def assert_no_credential(launches: list[dict[str, str]]) -> None:
    for env in launches:
        # Synthetic names only: the recorder never captures an ambient variable, so a failure
        # prints the names that leaked and nothing else.
        assert sorted(name for name in env if name in CREDENTIALS) == []
        assert env[VALUE_IN] == ""


def test_the_children_of_an_evaluation_receive_no_optimizer_or_analyst_credential(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from clo.cli.app import app as clo_app

    plant_credentials(monkeypatch, target)
    monkeypatch.setenv("COMFYUI_URL", DECLARED_URL)
    records = install_recording_programs(
        tmp_path / "children", monkeypatch, CREDENTIALS, names=("COMFYUI_URL",)
    )

    result = CliRunner().invoke(clo_app, ["evaluate", "-d", str(target), "-o", "json"])

    servers = recorded(records, "npx")
    assert servers, result.output
    assert {env["COMFYUI_URL"] for env in servers} == {DECLARED_URL}
    seed_derivations = recorded(records, "git")
    assert seed_derivations, "the chain seed's git subprocess did not run through the recorder"
    assert_no_credential([*servers, *seed_derivations])


def test_the_seed_derivation_of_an_optimization_execution_receives_no_credential(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from clo.models.evaluation import ExecutionConfig

    from tests.support.adapter import make_adapter, optimus_context
    from tests.support.models import ModelConnector

    plant_credentials(monkeypatch, target)
    records = install_recording_programs(tmp_path / "children", monkeypatch, CREDENTIALS)
    experiment_dir = target / "clo" / "output" / "run-1" / "exp-1"
    config = ExecutionConfig(
        policy_path=tmp_path / "policy.yaml",
        trace_dir=tmp_path / "traces",
        project_dir=target,
        run_id="run-1",
        experiment_id="exp-1",
        attempt_id="attempt-001",
        experiment_dir=experiment_dir,
        output_dir=experiment_dir / "attempt-001",
    )

    manifest = optimus_context(target).manifest
    adapter = make_adapter(ModelConnector(FakeRunSource()))
    adapter.run(target, manifest, approved(adapter, target, manifest, config))

    launches = recorded(records, "git")
    assert launches
    assert_no_credential(launches)


def test_the_children_of_an_import_receive_no_optimizer_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in OPTIMIZER_KEYS.items():
        monkeypatch.setenv(name, value)
    records = install_recording_programs(tmp_path / "children", monkeypatch, CREDENTIALS)
    source = tmp_path / "workflow.json"
    source.write_bytes((FIXTURES / "t2i_ui.json").read_bytes())
    connector = Connector(FakeCatalogSource(t2i_catalog()))

    result = CliRunner().invoke(
        comfy_opt_app,
        ["import", str(source), str(tmp_path / "experiment")],
        obj=CliDeps(connect=connector),
    )

    assert result.exit_code == 0, result.output
    launches = recorded(records, "git")
    assert launches
    assert_no_credential(launches)
