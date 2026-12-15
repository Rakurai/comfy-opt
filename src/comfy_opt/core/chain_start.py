"""The checks the chain's first run makes before it claims a directory or calls anything.

They run in a fixed order so a missing setting is named before a git fault is looked for: role
endpoints configured, each key variable set and non-empty, the working tree clean, the output
directory ignored. A refusal names paths and variables, never file content or a key. The
reachability probe is not here.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.platform_schemas import PlatformConfig


def check_chain_start(
    plugin_dir: Path,
    config: PlatformConfig,
    output_dir: Path,
    environ: Mapping[str, str],
) -> None:
    """Raise `ComfyOptError` naming the first unmet precondition; return when all hold."""
    endpoints = config.role_endpoints
    if endpoints is None:
        raise ComfyOptError(
            "role_endpoints_missing",
            "platform_config has no role_endpoints; configure the frontier and local endpoints",
        )
    for role, endpoint in (("frontier", endpoints.frontier), ("local", endpoints.local)):
        if not environ.get(endpoint.api_key_env):
            raise ComfyOptError(
                "endpoint_key_missing",
                f"the {role} endpoint's key variable {endpoint.api_key_env} is unset or empty",
                {"role": role, "variable": endpoint.api_key_env},
            )
    dirty = _dirty_paths(plugin_dir)
    if dirty:
        raise ComfyOptError(
            "target_not_clean",
            "the working tree is not clean; commit or remove: " + ", ".join(dirty),
            {"paths": dirty},
        )
    if not _is_ignored(plugin_dir, output_dir):
        raise ComfyOptError(
            "output_not_ignored",
            f"the output directory {_relative(plugin_dir, output_dir)} is not gitignored",
            {"path": str(_relative(plugin_dir, output_dir))},
        )


def _git(
    plugin_dir: Path, *args: str, ok: tuple[int, ...] = (0,)
) -> subprocess.CompletedProcess[bytes]:
    try:
        command = ["git", "-C", str(plugin_dir), *args]
        done = subprocess.run(command, capture_output=True, check=False)
    except OSError as error:
        raise ComfyOptError("git_failed", f"git {args[0]} failed: {error}") from error
    if done.returncode not in ok:
        detail = done.stderr.decode(errors="replace").strip()
        raise ComfyOptError("git_failed", f"git {args[0]} failed: {detail}", {"command": args[0]})
    return done


def _dirty_paths(plugin_dir: Path) -> list[str]:
    """Paths git reports as changed, untracked or staged, from the NUL-separated format."""
    out = _git(plugin_dir, "status", "--porcelain", "-z", "--untracked-files=all").stdout
    fields = out.decode(errors="replace").split("\0")
    paths: list[str] = []
    index = 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC" or entry[1] in "RC":
            index += 1  # a rename or copy is followed by its source path
    return paths


def _relative(plugin_dir: Path, output_dir: Path) -> Path:
    try:
        return output_dir.relative_to(plugin_dir)
    except ValueError:
        return output_dir


def _is_ignored(plugin_dir: Path, output_dir: Path) -> bool:
    """Whether git ignores the directory, judged by a trailing-slash path so it need not exist."""
    relative = _relative(plugin_dir, output_dir).as_posix().rstrip("/") + "/"
    done = _git(plugin_dir, "check-ignore", "-q", "--", relative, ok=(0, 1))
    return done.returncode == 0
