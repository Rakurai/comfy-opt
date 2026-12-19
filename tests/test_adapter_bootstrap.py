"""R5e: the registered platform starts an empty project and declares its structural paths.

`bootstrap` is called on the adapter the way Optimus calls it and its manifest is compared with what
the importer writes for a project of the same name, read back through Optimus's own manifest model
and declaration check. The hooks are plain methods, so no test needs a protocol the pinned Optimus
does not yet ship.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from clo.core.secrets import check_declarations
from clo.models.manifest import Manifest

from tests.support.adapter import make_adapter
from tests.support.creation import permitted_by
from tests.support.targets import import_t2i

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_a_started_project_declares_what_an_imported_one_declares(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)
    imported = Manifest.model_validate_json((target / "clo" / "manifest.json").read_text())

    started = make_adapter().bootstrap(target.name)

    assert started == imported
    check_declarations(started)


def test_starting_a_project_reads_no_service_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def connect(url: str) -> None:
        asked.append(url)
        raise AssertionError("starting a project must not reach ComfyUI")

    monkeypatch.setenv("COMFYUI_URL", "http://sentinel.invalid:8188")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    started = make_adapter(connect=connect).bootstrap("fresh")

    assert asked == []
    assert list(work.iterdir()) == []
    assert "sentinel" not in started.model_dump_json()


def test_the_structural_paths_are_the_two_declaration_files_beyond_the_editable_surface() -> None:
    adapter = make_adapter()

    paths = adapter.structural_paths()

    assert sorted(paths) == ["bindings.yaml", "workflow-inputs.yaml"]
    assert not any(permitted_by(path, adapter.bootstrap("fresh").surface) for path in paths)
