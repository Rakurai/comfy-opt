"""R1, R4 and R5 at the importer: what lands in the target, and that failure writes nothing."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.importer import import_workflow
from tests.support.catalogs import t2i_catalog
from tests.support.fakes import FakeCatalogSource, UnreachableSource
from tests.support.ui import FIXTURES, load_fixture


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


@pytest.fixture(autouse=True)
def no_git_identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # A machine with no configured git identity must still be able to import.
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


def test_import_creates_a_git_target_with_one_baseline_commit(tmp_path: Path) -> None:
    source = write_source(tmp_path)
    target = tmp_path / "experiment"

    result = import_workflow(source, target, FakeCatalogSource(t2i_catalog()))

    assert sorted(p.name for p in target.iterdir() if p.name != ".git") == [
        ".gitignore",
        "AGENTS.md",
        "bindings.yaml",
        "clo",
        "goal.yaml",
        "input",
        "source.json",
        "surfaces",
        "template.json",
    ]
    assert (target / "source.json").read_bytes() == source.read_bytes()
    assert json.loads((target / "template.json").read_text()) == load_fixture(
        "t2i_api_expected.json"
    )
    assert git(target, "rev-list", "--count", "HEAD") == "1"
    assert git(target, "status", "--porcelain") == ""
    assert git(target, "ls-tree", "-r", "--name-only", "HEAD").split() == [
        ".gitignore",
        "AGENTS.md",
        "bindings.yaml",
        "clo/manifest.json",
        "clo/policy.yaml",
        "goal.yaml",
        "input/.gitkeep",
        "source.json",
        "surfaces/misc.yaml",
        "surfaces/model.yaml",
        "surfaces/prompts.yaml",
        "surfaces/sampler.yaml",
        "template.json",
    ]
    assert result.commit == git(target, "rev-parse", "HEAD")
    assert Path(result.target) == target.resolve()
    assert result.nodes == 7


def test_only_the_node_types_the_workflow_needs_are_read_from_the_catalog(tmp_path: Path) -> None:
    catalog_source = FakeCatalogSource(t2i_catalog())

    import_workflow(write_source(tmp_path), tmp_path / "experiment", catalog_source)

    assert catalog_source.requested == [
        frozenset(
            {"CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "KSampler",
             "VAEDecode", "SaveImage"}
        )
    ]


def assert_nothing_written(tmp_path: Path, source: Path) -> None:
    assert sorted(p.name for p in tmp_path.iterdir()) == [source.name]


def test_node_type_absent_from_the_catalog_fails_and_writes_nothing(tmp_path: Path) -> None:
    source = write_source(tmp_path)
    reduced = FakeCatalogSource(t2i_catalog().model_copy(update={"nodes": {
        k: v for k, v in t2i_catalog().nodes.items() if k != "KSampler"
    }}))

    with pytest.raises(ComfyOptError) as raised:
        import_workflow(source, tmp_path / "experiment", reduced)

    assert raised.value.code == "unknown_node_type"
    assert raised.value.details["node_type"] == "KSampler"
    assert_nothing_written(tmp_path, source)


def test_group_node_fails_before_comfyui_is_contacted(tmp_path: Path) -> None:
    document = load_fixture("t2i_ui.json")
    document["nodes"][1]["type"] = "workflow>PromptPair"
    source = write_source(tmp_path, document)
    catalog_source = FakeCatalogSource(t2i_catalog())

    with pytest.raises(ComfyOptError) as raised:
        import_workflow(source, tmp_path / "experiment", catalog_source)

    assert raised.value.code == "unsupported_construct"
    assert raised.value.details["node_id"] == "6"
    assert catalog_source.requested == []
    assert_nothing_written(tmp_path, source)


def test_unreachable_comfyui_fails_typed_and_writes_nothing(tmp_path: Path) -> None:
    source = write_source(tmp_path)
    down = UnreachableSource(ComfyUnreachableError("ComfyUI is not reachable"))

    with pytest.raises(ComfyUnreachableError):
        import_workflow(source, tmp_path / "experiment", down)

    assert_nothing_written(tmp_path, source)


def test_api_format_input_is_rejected_and_writes_nothing(tmp_path: Path) -> None:
    source = write_source(tmp_path, load_fixture("t2i_api_expected.json"))

    with pytest.raises(ComfyOptError) as raised:
        import_workflow(source, tmp_path / "experiment", FakeCatalogSource(t2i_catalog()))

    assert raised.value.code == "api_format_rejected"
    assert_nothing_written(tmp_path, source)


def test_existing_target_is_refused_and_left_alone(tmp_path: Path) -> None:
    source = write_source(tmp_path)
    target = tmp_path / "experiment"
    target.mkdir()
    (target / "keep.txt").write_text("mine")

    with pytest.raises(ComfyOptError) as raised:
        import_workflow(source, target, FakeCatalogSource(t2i_catalog()))

    assert raised.value.code == "target_exists"
    assert [p.name for p in target.iterdir()] == ["keep.txt"]


def test_missing_and_unparseable_sources_fail_with_their_own_codes(tmp_path: Path) -> None:
    catalog_source = FakeCatalogSource(t2i_catalog())
    garbage = tmp_path / "garbage.json"
    garbage.write_text("{not json")

    with pytest.raises(ComfyOptError) as missing:
        import_workflow(tmp_path / "absent.json", tmp_path / "a", catalog_source)
    with pytest.raises(ComfyOptError) as unparseable:
        import_workflow(garbage, tmp_path / "b", catalog_source)

    assert missing.value.code == "source_not_found"
    assert unparseable.value.code == "invalid_workflow"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["garbage.json"]
