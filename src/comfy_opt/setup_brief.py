from __future__ import annotations

from pathlib import Path

BRIEF_FILE = "AGENTS.md"


def write_setup_brief(target_dir: Path) -> list[str]:
    """Write the setup brief under `target_dir`; return its path."""
    raise NotImplementedError


def write_input_scaffold(target_dir: Path) -> list[str]:
    """Write the `input/` placeholder and an empty `bindings.yaml`; return their paths."""
    raise NotImplementedError
