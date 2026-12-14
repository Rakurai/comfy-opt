"""R3 and R4 at import: findings are reported on the result and never undo what import wrote."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from comfy_opt.cli import CliDeps, app
from comfy_opt.core.checks import Finding, FindingTarget
from comfy_opt.importer import import_workflow
from tests.support.catalogs import t2i_catalog
from tests.support.fakes import Connector, FakeCatalogSource
from tests.support.targets import git
from tests.support.ui import FIXTURES

pytestmark = pytest.mark.usefixtures("isolated_git")

CANNED = (
    Finding(
        severity="error",
        rule="freeze_node_unknown",
        message="clo/policy.yaml: frozen node 99 is not in template.json",
        target=FindingTarget(file="clo/policy.yaml", node_id="99", key="seed"),
    ),
    Finding(
        severity="warning",
        rule="extra_context_long_prose",
        message="goal.yaml: top-level key 'style_guide' holds long prose",
        target=FindingTarget(file="goal.yaml"),
    ),
)


@pytest.fixture
def canned_checks(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Replace the importer's call to the checks with one that finds problems.

    Records the directory it was given and whether the target was fully written by then.
    """
    seen: list[Path] = []

    def check(target: Path) -> tuple[Finding, ...]:
        assert (target / "template.json").is_file()
        assert (target / ".git").is_dir()
        seen.append(target)
        return CANNED

    monkeypatch.setattr("comfy_opt.importer.check_target", check, raising=False)
    return seen


def write_source(tmp_path: Path) -> Path:
    source = tmp_path / "workflow.json"
    source.write_bytes((FIXTURES / "t2i_ui.json").read_bytes())
    return source


def test_a_fresh_import_reports_an_empty_findings_list(tmp_path: Path) -> None:
    result = import_workflow(
        write_source(tmp_path), tmp_path / "experiment", FakeCatalogSource(t2i_catalog())
    )

    assert result.findings == ()


def test_findings_are_reported_on_the_result_and_the_target_is_kept(
    tmp_path: Path, canned_checks: list[Path]
) -> None:
    target = tmp_path / "experiment"

    result = import_workflow(write_source(tmp_path), target, FakeCatalogSource(t2i_catalog()))

    assert result.findings == CANNED
    assert [p.resolve() for p in canned_checks] == [target.resolve()]
    assert git(target, "rev-parse", "HEAD") == result.commit
    assert git(target, "status", "--porcelain") == ""
    assert (target / "surfaces" / "sampler.yaml").is_file()


def test_the_cli_exits_zero_and_prints_the_findings_in_the_result(
    tmp_path: Path, canned_checks: list[Path]
) -> None:
    connector = Connector(FakeCatalogSource(t2i_catalog()))

    result = CliRunner().invoke(
        app,
        ["import", str(write_source(tmp_path)), str(tmp_path / "experiment")],
        obj=CliDeps(connect=connector),
    )

    assert result.exit_code == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["findings"] == [
        {
            "severity": "error",
            "rule": "freeze_node_unknown",
            "message": "clo/policy.yaml: frozen node 99 is not in template.json",
            "target": {"file": "clo/policy.yaml", "node_id": "99", "key": "seed"},
        },
        {
            "severity": "warning",
            "rule": "extra_context_long_prose",
            "message": "goal.yaml: top-level key 'style_guide' holds long prose",
            "target": {"file": "goal.yaml", "node_id": None, "key": None},
        },
    ]
    assert (tmp_path / "experiment" / "template.json").is_file()
