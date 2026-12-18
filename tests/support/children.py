"""Stand-ins for the programs comfy-opt launches, recording the environment each one starts with.

`install_recording_programs` puts a `git` and an `npx` first on `PATH`. The `git` records its
environment and runs the real git; the `npx` (which launches the ComfyUI MCP server) records its
environment and exits at once, so no server starts. A test then reads what each child was given,
which is the process boundary itself rather than a mock of the code that crosses it.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import pytest

OPTIMIZER_ENV = "COMFY_OPT_TEST_OPTIMIZER_KEY"
OPTIMIZER_KEYS = {
    OPTIMIZER_ENV: "sk-synthetic-optimizer-6b1f",
    "ANTHROPIC_API_KEY": "sk-synthetic-anthropic-0c3a",
    "ANTHROPIC_AUTH_TOKEN": "sk-synthetic-token-91de",
    "CLAUDE_CODE_OAUTH_TOKEN": "sk-synthetic-oauth-47aa",
    "AWS_BEARER_TOKEN_BEDROCK": "sk-synthetic-bedrock-d205",
}
"""Synthetic optimizer credentials by variable name. The first is the one a policy's
`optimizer.api_key_env` names; the rest are the SDK's own."""


def install_recording_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Shadow `git` and `npx`; return the directory their environment dumps land in."""
    real_git = shutil.which("git")
    assert real_git is not None
    programs = tmp_path / "programs"
    records = tmp_path / "records"
    programs.mkdir(parents=True)
    records.mkdir(parents=True)
    scripts = {
        "git": f'#!/bin/sh\nenv > "{records}/git-$$.env"\nexec "{real_git}" "$@"\n',
        "npx": f'#!/bin/sh\nenv > "{records}/npx-$$.env"\nexit 1\n',
    }
    for name, text in scripts.items():
        path = programs / name
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}{os.environ['PATH']}")
    return records


def recorded(records: Path, program: str) -> list[dict[str, str]]:
    """The environment of each launch of `program`, in no particular order."""
    launches: list[dict[str, str]] = []
    for path in sorted(records.glob(f"{program}-*.env")):
        pairs = [line.partition("=") for line in path.read_text().splitlines() if "=" in line]
        launches.append({name: value for name, _, value in pairs})
    return launches
