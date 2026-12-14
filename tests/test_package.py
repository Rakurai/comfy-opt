"""R7 and R9: the package's tooling surface, the core layer boundary, and the primer row."""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).parent.parent
SRC = REPO / "src" / "comfy_opt"
PYPROJECT = tomllib.loads((REPO / "pyproject.toml").read_text())


def test_console_script_points_at_the_cli_app() -> None:
    assert PYPROJECT["project"]["scripts"] == {"comfy-opt": "comfy_opt.cli:app"}


def test_optimus_is_pinned_to_a_full_commit_sha() -> None:
    source = PYPROJECT["tool"]["uv"]["sources"]["clo"]

    assert re.fullmatch(r"[0-9a-f]{40}", source["rev"])


def test_smoke_marker_is_registered_and_excluded_from_the_default_run() -> None:
    options = PYPROJECT["tool"]["pytest"]["ini_options"]

    assert any(m.startswith("smoke:") for m in options["markers"])
    assert "not smoke" in options["addopts"]
    assert "--strict-markers" in options["addopts"]


def test_ruff_and_strict_mypy_are_configured() -> None:
    assert PYPROJECT["tool"]["ruff"]["line-length"] == 100
    assert PYPROJECT["tool"]["mypy"]["strict"] is True


def imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module)
    return modules


def test_core_imports_neither_optimus_nor_the_comfyui_transport() -> None:
    forbidden = ("clo", "mcp", "httpx", "requests", "websockets", "comfy_opt.comfy_client")
    offenders = {
        f"{path.relative_to(SRC)} imports {module}"
        for path in (SRC / "core").rglob("*.py")
        for module in imported_modules(path)
        if any(module == name or module.startswith(f"{name}.") for name in forbidden)
    }

    assert offenders == set()


def test_only_the_facade_names_the_artokun_tool_schema() -> None:
    offenders = {
        path.name
        for path in SRC.rglob("*.py")
        if path.name != "comfy_client.py" and "get_node_info" in path.read_text()
    }

    assert offenders == set()


def test_primer_validation_row_names_the_repository_commands() -> None:
    primer = (REPO / "docs" / "agents" / "workflow.md").read_text()
    row = next(line for line in primer.splitlines() if line.startswith("| Validation command"))

    assert "Not yet defined" not in row
    for command in ("ruff", "mypy", "pytest"):
        assert command in row
