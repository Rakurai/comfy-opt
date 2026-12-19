"""Stand-ins for the programs comfy-opt launches, recording which synthetic names each one sees.

`install_recording_programs` puts a `git` and an `npx` first on `PATH`. The `git` records and runs
the real git; the `npx` (which launches the ComfyUI MCP server) records and exits at once, so no
server starts. A test then reads what each child was given, which is the process boundary itself
rather than a mock of the code that crosses it.

A child never records its whole environment: ambient values belong to the machine running the
tests and must not reach a file or a failure message. It records only the watched synthetic names
and values the test planted. For each watched name it writes `NAME=value`, and for each synthetic
secret value it writes `VALUE_IN=<name>` for every variable that holds it, even under another name.
"""

from __future__ import annotations

import os
import shlex
import shutil
import stat
from collections.abc import Mapping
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

VALUE_IN = "VALUE_IN"


def _recorder(
    records: Path, program: str, names: tuple[str, ...], secrets: Mapping[str, str], tail: str
) -> str:
    """A shell script recording the watched names that are set and the holders of each secret."""
    lines = ["#!/bin/sh", f"out={shlex.quote(str(records))}/{program}-$$.env", ': > "$out"']
    for name in (*names, *secrets):
        lines.append(
            f'if [ -n "${{{name}+x}}" ]; then printf \'%s=%s\\n\' {name} "${name}" >> "$out"; fi'
        )
    # Find which variables hold a synthetic secret without printing any other value.
    for value in secrets.values():
        lines.append(
            f'env | while IFS= read -r line; do case "$line" in *={shlex.quote(value)}*) '
            f'printf \'{VALUE_IN}=%s\\n\' "${{line%%=*}}" >> "$out";; esac; done'
        )
    lines.append(tail)
    return "\n".join(lines) + "\n"


def install_recording_programs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    secrets: Mapping[str, str],
    *,
    names: tuple[str, ...] = (),
) -> Path:
    """Shadow `git` and `npx`; return the directory their records land in.

    `secrets` maps each synthetic secret name to its synthetic value; a child records the names
    that are set and every variable holding one of the values. `names` lists further synthetic
    variables, such as an address, whose values are recorded too. The adapter reaches ComfyUI
    through the real client again, so the `npx` it starts is the recorder.
    """
    import comfy_opt.adapter
    from comfy_opt.comfy_client import ComfyClient

    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", ComfyClient.connect)
    real_git = shutil.which("git")
    assert real_git is not None
    programs = tmp_path / "programs"
    records = tmp_path / "records"
    programs.mkdir(parents=True)
    records.mkdir(parents=True)
    scripts = {
        "git": _recorder(records, "git", names, secrets, f'exec {shlex.quote(real_git)} "$@"'),
        "npx": _recorder(records, "npx", names, secrets, "exit 1"),
    }
    for name, text in scripts.items():
        path = programs / name
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}{os.environ['PATH']}")
    return records


def recorded(records: Path, program: str) -> list[dict[str, str]]:
    """What each launch of `program` recorded: `NAME=value` pairs and `VALUE_IN` holders."""
    launches: list[dict[str, str]] = []
    for path in sorted(records.glob(f"{program}-*.env")):
        launch: dict[str, str] = {}
        holders: list[str] = []
        for line in path.read_text().splitlines():
            name, _, value = line.partition("=")
            if name == VALUE_IN:
                holders.append(value)
            else:
                launch[name] = value
        launch[VALUE_IN] = ",".join(sorted(holders))
        launches.append(launch)
    return launches
