"""R1 to R4: what `import` writes into the target's baseline commit besides the template.

The expected surface contents and optimus files are written out by hand from the stated rules.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from comfy_opt.importer import import_workflow
from tests.support.catalogs import CLIP_TEXT, catalog, node_spec, widget
from tests.support.fakes import FakeCatalogSource
from tests.support.targets import (
    git,
    import_t2i,
    is_connection,
    load_yaml,
    surface_files,
)
from tests.support.ui import ui_node, ui_workflow


@pytest.fixture(autouse=True)
def no_git_identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")


def test_text_to_image_import_writes_the_four_surface_files(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)

    assert surface_files(target) == {
        "prompts.yaml": {
            "6": {"text": "beautiful scenery nature glass bottle landscape"},
            "7": {"text": "text, watermark"},
        },
        "sampler.yaml": {
            "3": {
                "seed": 156680208700286,
                "steps": 20,
                "cfg": 8,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1,
            }
        },
        "model.yaml": {"4": {"ckpt_name": "v1-5-pruned-emaonly.safetensors"}},
        "misc.yaml": {
            "5": {"width": 512, "height": 512, "batch_size": 1},
            "9": {"filename_prefix": "ComfyUI"},
        },
    }


def test_surface_files_are_keyed_by_node_id_strings(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)

    keys = [key for entries in surface_files(target).values() for key in entries]

    assert sorted(keys) == ["3", "4", "5", "6", "7", "9"]
    assert all(isinstance(key, str) for key in keys)


def test_every_value_input_of_the_template_is_surfaced_once_and_no_connection_is(
    tmp_path: Path,
) -> None:
    target, _ = import_t2i(tmp_path)
    template = json.loads((target / "template.json").read_text())

    surfaced: list[tuple[str, str, object]] = [
        (node_id, name, value)
        for entries in surface_files(target).values()
        for node_id, inputs in entries.items()
        for name, value in inputs.items()
    ]

    expected = [
        (node_id, name, value)
        for node_id, spec in template.items()
        for name, value in spec["inputs"].items()
        if not is_connection(value)
    ]
    assert sorted(surfaced, key=repr) == sorted(expected, key=repr)


@pytest.mark.parametrize(
    "text",
    ["yes: no # not a comment\nsecond line", "007", "null", "true", "~", "  padded  ", "a'b\"c"],
)
def test_awkward_string_values_survive_the_yaml_round_trip(tmp_path: Path, text: str) -> None:
    document = ui_workflow(
        [ui_node(1, "CLIPTextEncode", inputs=[("clip", "CLIP")], widgets=[text])], []
    )
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(document))

    import_workflow(source, tmp_path / "experiment", FakeCatalogSource(catalog(CLIP_TEXT)))

    assert load_yaml(tmp_path / "experiment" / "surfaces" / "prompts.yaml") == {"1": {"text": text}}


def test_a_node_type_the_grouping_does_not_recognize_surfaces_in_misc(tmp_path: Path) -> None:
    frobnicate = node_spec("Frobnicate", widget("amount"), widget("label"))
    document = ui_workflow([ui_node(2, "Frobnicate", widgets=[3, "x"])], [])
    source = tmp_path / "workflow.json"
    source.write_text(json.dumps(document))

    import_workflow(source, tmp_path / "experiment", FakeCatalogSource(catalog(frobnicate)))

    assert surface_files(tmp_path / "experiment") == {
        "misc.yaml": {"2": {"amount": 3, "label": "x"}}
    }


def test_baseline_commit_holds_source_template_surfaces_manifest_policy_goal_and_gitignore(
    tmp_path: Path,
) -> None:
    target, result = import_t2i(tmp_path)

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
    assert git(target, "rev-list", "--count", "HEAD") == "1"
    assert git(target, "status", "--porcelain") == ""
    assert result.commit == git(target, "rev-parse", "HEAD")


def test_manifest_declares_the_surfaces_directory_and_the_template_as_surface_entries(
    tmp_path: Path,
) -> None:
    target, _ = import_t2i(tmp_path)

    manifest = json.loads((target / "clo" / "manifest.json").read_text())

    assert manifest["platform"] == "comfy-opt"
    assert isinstance(manifest["id"], str) and manifest["id"]
    assert isinstance(manifest["name"], str) and manifest["name"]
    entries = manifest["surface"]
    assert len({entry["id"] for entry in entries}) == len(entries)
    directories = [e for e in entries if e.get("directory")]
    files = [e for e in entries if not e.get("directory")]
    assert [e["path"].rstrip("/") for e in directories] == ["surfaces"]
    assert [e["path"] for e in files] == ["template.json"]


def test_policy_has_an_empty_freeze_section_and_the_objective_optimus_requires(
    tmp_path: Path,
) -> None:
    target, _ = import_t2i(tmp_path)

    policy = load_yaml(target / "clo" / "policy.yaml")

    assert policy["platform_policy"]["tuning"] == {"frozen": []}
    primary_metric = policy["objective"]["primary_metric"]
    assert isinstance(primary_metric, str) and primary_metric
