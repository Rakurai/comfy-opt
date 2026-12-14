"""R1: optimus finds platform `comfy-opt` through the `clo.platforms` entry-point group.

The adapter subclasses optimus's base adapter and overrides the four execution methods. Until
the run path exists, `run`, `evaluate` and `has_comparable_output` fail with the typed error
`run_not_available` instead of returning something that looks like a result. Only the adapter
module imports optimus, so the rest of the package stays testable without it.
"""

from __future__ import annotations

from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from comfy_opt.core.errors import ERROR_CODES
from tests.support.adapter import assert_run_not_available, make_adapter
from tests.support.targets import import_t2i
from tests.test_package import PYPROJECT, SRC, imported_modules

runner = CliRunner()

ADAPTER_PATH = "comfy_opt.adapter:ComfyOptPlatformAdapter"


def test_pyproject_declares_the_adapter_under_the_clo_platforms_group() -> None:
    declared = PYPROJECT["project"]["entry-points"]["clo.platforms"]

    assert declared == {"comfy-opt": ADAPTER_PATH}


def test_the_installed_environment_registers_the_entry_point() -> None:
    registered = {e.name: e.value for e in entry_points(group="clo.platforms")}

    assert registered.get("comfy-opt") == ADAPTER_PATH


def test_the_registry_resolves_the_platform_name_without_importing_comfy_opt_by_hand() -> None:
    from clo.adapters.base_adapter import BasePlatformAdapter
    from clo.adapters.registry import load_adapter
    from clo.models.manifest import Manifest

    adapter = load_adapter(Manifest(id="t", name="t", platform="comfy-opt"))

    assert isinstance(adapter, BasePlatformAdapter)
    assert type(adapter).__module__ == "comfy_opt.adapter"
    assert type(adapter).__name__ == "ComfyOptPlatformAdapter"


def test_the_four_execution_methods_are_the_adapters_own() -> None:
    from clo.adapters.base_adapter import BasePlatformAdapter

    cls = type(make_adapter())

    assert issubclass(cls, BasePlatformAdapter)
    for method in ("scaffold_check", "run", "has_comparable_output", "evaluate"):
        assert method in vars(cls), method
    assert not getattr(cls, "__abstractmethods__", frozenset())


def test_the_run_path_fails_with_the_typed_error_until_it_exists(tmp_path: Path) -> None:
    from clo.models.evaluation import ExecutionConfig, RunnerOutput
    from clo.models.manifest import Manifest

    adapter = make_adapter()
    manifest = Manifest(id="t", name="t", platform="comfy-opt")
    config = ExecutionConfig(policy_path=tmp_path / "p.yaml", trace_dir=tmp_path / "traces")
    calls: list[Any] = [
        lambda: adapter.run(tmp_path, manifest, config),
        lambda: adapter.evaluate(RunnerOutput(), tmp_path, manifest),
        lambda: adapter.has_comparable_output(RunnerOutput()),
    ]

    for call in calls:
        with pytest.raises(Exception) as raised:  # noqa: B017 - the type is asserted below
            call()
        assert_run_not_available(raised.value)


def test_the_not_available_code_belongs_to_the_closed_error_set() -> None:
    assert "run_not_available" in ERROR_CODES


def test_clo_evaluate_on_an_imported_target_fails_loudly_with_the_typed_error(
    tmp_path: Path, isolated_git: None
) -> None:
    from clo.cli import app as clo_app

    target, _ = import_t2i(tmp_path)

    result = runner.invoke(clo_app, ["evaluate", "--plugin-dir", str(target)])

    assert result.exit_code != 0
    assert_run_not_available(result.exception)


def test_only_the_adapter_module_imports_optimus() -> None:
    importers = {
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if any(m == "clo" or m.startswith("clo.") for m in imported_modules(path))
    }

    assert importers <= {"adapter.py"}


def test_the_adapter_lives_in_its_own_top_level_module() -> None:
    assert (SRC / "adapter.py").is_file()
