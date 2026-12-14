"""R7: every error code the source raises belongs to the closed set defined in code."""

from __future__ import annotations

import ast
from pathlib import Path

from comfy_opt.core.errors import ERROR_CODES

SRC = Path(__file__).parent.parent / "src" / "comfy_opt"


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


def test_every_error_code_in_the_source_belongs_to_the_closed_set() -> None:
    assert literal_codes_in_source() <= ERROR_CODES
