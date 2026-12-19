"""R1, R4 and R5 at the converter: the one file it writes, and that failure writes nothing."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.importer import import_workflow
from tests.support.catalogs import t2i_catalog
from tests.support.fakes import FakeCatalogSource
from tests.support.ui import FIXTURES


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


@pytest.fixture(autouse=True)
def no_git_identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # The converter needs no git identity, and must not write any.
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    for name in ("NAME", "EMAIL"):
        monkeypatch.delenv(f"GIT_AUTHOR_{name}", raising=False)
        monkeypatch.delenv(f"GIT_COMMITTER_{name}", raising=False)


def write_source(directory: Path, document: object | None = None) -> Path:
    path = directory / "workflow.json"
    if document is None:
        # Awkward spacing and no trailing newline: only a byte copy preserves it.
        path.write_bytes((FIXTURES / "t2i_ui.json").read_bytes().rstrip() + b"   ")
    else:
        path.write_text(json.dumps(document))
    return path


def test_an_existing_output_file_is_refused_and_left_alone(tmp_path: Path) -> None:
    source = write_source(tmp_path)
    target = tmp_path / "api.json"
    target.write_text("mine")

    with pytest.raises(ComfyOptError) as raised:
        import_workflow(source, target, FakeCatalogSource(t2i_catalog()))

    assert raised.value.code == "target_exists"
    assert target.read_text() == "mine"
