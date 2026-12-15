from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def isolated_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Hide the machine's git configuration so an import cannot depend on it."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")


@pytest.fixture
def chain_environment(monkeypatch: pytest.MonkeyPatch, isolated_git: None) -> None:
    """The keys the configured endpoints name, a git identity for optimus's commits, and no
    environment that could select an endpoint by itself."""
    from tests.support.optimize import FRONTIER_KEY, FRONTIER_KEY_ENV, LOCAL_KEY, LOCAL_KEY_ENV

    monkeypatch.setenv(FRONTIER_KEY_ENV, FRONTIER_KEY)
    monkeypatch.setenv(LOCAL_KEY_ENV, LOCAL_KEY)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "chain")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "chain@localhost")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "chain")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "chain@localhost")
    for name in ("COMFY_OPT_RUN_ID", "COMFYUI_URL", "OPENAI_BASE_URL", "AZURE_AI_PROJECT_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
