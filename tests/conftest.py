from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def isolated_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Hide the machine's git configuration, and give commits a fixed identity, so a test cannot
    depend on either."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    for name in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{name}_NAME", "test")
        monkeypatch.setenv(f"GIT_{name}_EMAIL", "test@localhost")


@pytest.fixture(autouse=True)
def no_live_comfyui(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reaches a real ComfyUI: an adapter built without a connector finds it unreachable.
    A test that wants a server installs its own connector over this one."""
    import comfy_opt.adapter
    from comfy_opt.comfy_client import ComfyUnreachableError

    def unreachable(url: str) -> object:
        raise ComfyUnreachableError("no ComfyUI in an offline test")

    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", unreachable)
