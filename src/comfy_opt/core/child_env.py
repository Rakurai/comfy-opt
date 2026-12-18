"""The environment of a process comfy-opt starts: the runtime it needs to start, and nothing else.

A child inherits no ambient variable, so an optimizer credential or an analyst key in the parent's
environment never reaches it. A child that needs a declared value is given it explicitly. Pure: no
optimus.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

RUNTIME_NAMES = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "TMPDIR",
    "TEMP",
    "TMP",
    "VIRTUAL_ENV",
    "SYSTEMROOT",
    "COMSPEC",
    "PATHEXT",
)
"""What a child needs to start and find its interpreter. Never a credential."""

GIT_CONFIGURATION = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM")
"""Which git configuration files to read: settings, never credentials."""


def child_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """The runtime variables this process holds, then `extra` (declared values) over them."""
    kept = {name: os.environ[name] for name in RUNTIME_NAMES if name in os.environ}
    return {**kept, **(extra or {})}


def git_environment() -> dict[str, str]:
    """The environment of a `git` child: the runtime and which configuration files to read."""
    configuration = {name: os.environ[name] for name in GIT_CONFIGURATION if name in os.environ}
    return child_environment(configuration)
