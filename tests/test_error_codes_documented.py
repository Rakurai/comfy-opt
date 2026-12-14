"""R7: the CLI contract names every error code the commands can emit.

The code list is written out by hand. The source scan keeps it complete: a code added to the
source without being listed here, and so without being documented, fails the first test.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).parent.parent
SRC = REPO / "src" / "comfy_opt"
CONTRACT = REPO / "docs" / "architecture.md"

EMITTED_CODES = frozenset(
    {
        "api_format_rejected",
        "catalog_unrecognized",
        "comfy_unreachable",
        "git_failed",
        "internal_error",
        "invalid_template",
        "invalid_workflow",
        "not_an_experiment_target",
        "source_not_found",
        "target_exists",
        "unknown_node_type",
        "unresolvable_bypass",
        "unsupported_construct",
        "widget_mismatch",
    }
)


def literal_codes_in_source() -> set[str]:
    """First-argument string literals of `ComfyOptError(...)` and `super().__init__(...)` calls."""
    codes: set[str] = set()
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            first = node.args[0]
            func = node.func
            is_error = isinstance(func, ast.Name) and func.id == "ComfyOptError"
            is_super_init = (
                isinstance(func, ast.Attribute)
                and func.attr == "__init__"
                and isinstance(func.value, ast.Call)
                and isinstance(func.value.func, ast.Name)
                and func.value.func.id == "super"
            )
            if (is_error or is_super_init) and isinstance(first, ast.Constant):
                codes.add(str(first.value))
    return codes


def test_every_error_code_in_the_source_is_a_known_emitted_code() -> None:
    assert literal_codes_in_source() <= EMITTED_CODES


def test_the_cli_contract_names_every_emitted_error_code() -> None:
    contract = CONTRACT.read_text()

    undocumented = {code for code in EMITTED_CODES if f"`{code}`" not in contract}

    assert undocumented == set()
