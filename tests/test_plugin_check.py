"""R2: Check returns every domain objection in one round and never objects to quality.

The parent and candidate trees are plain directories, as Optimus supplies them. ComfyUI is the
scripted fake: it knows the text-to-image node classes and the one installed checkpoint.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from comfy_opt.comfy_client import ComfyUnreachableError
from tests.support.models import SD15
from tests.support.plugin import check_context, edit_workflow, make_plugin, workflow_project
from tests.support.run_source import FakeRunSource
from tests.support.ui import FIXTURES

FROZEN_SEED = {"frozen": [{"node_id": "3", "key": "seed"}]}


def trees(tmp_path: Path) -> tuple[Path, Path]:
    return workflow_project(tmp_path, "candidate"), workflow_project(tmp_path, "parent")


def objections(candidate: Path, parent: Path, *, plugin: Any = None, **settings: Any) -> list[Any]:
    plugin = plugin or make_plugin()
    return list(plugin.check("", check_context(candidate, parent, **settings)))


def test_an_unchanged_tree_passes(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    assert objections(candidate, parent, **FROZEN_SEED) == []


def test_a_changed_frozen_input_is_one_objection_naming_node_and_key(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    edit_workflow(candidate, lambda w: w["3"]["inputs"].update(seed=7))

    [found] = objections(candidate, parent, **FROZEN_SEED)

    assert "3" in found.message
    assert "seed" in found.message
    assert found.path == "workflow.json"


def test_a_parent_without_a_workflow_has_nothing_to_compare(tmp_path: Path) -> None:
    candidate = workflow_project(tmp_path, "candidate")
    parent = tmp_path / "parent"
    parent.mkdir()

    assert objections(candidate, parent, **FROZEN_SEED) == []


def test_a_project_image_path_that_is_no_file_is_an_objection(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    loader = {"class_type": "LoadImage", "inputs": {"image": "input/no.png"}}
    edit_workflow(candidate, lambda w: w.update({"10": loader}))

    [found] = objections(candidate, parent)

    assert "10" in found.message
    assert "input/" in found.message


def test_a_ui_format_workflow_is_refused_naming_the_import_command(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_bytes((FIXTURES / "t2i_ui.json").read_bytes())

    [found] = objections(candidate, parent)

    assert "comfy-opt import" in found.message
    assert found.path == "workflow.json"


def test_an_unreadable_workflow_is_one_objection(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_text("{not json")

    [found] = objections(candidate, parent)

    assert found.path == "workflow.json"


def test_an_uninstalled_class_and_a_missing_model_name_their_nodes(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    def mutate(workflow: dict[str, Any]) -> None:
        workflow["8"]["class_type"] = "NoSuchDecoder"
        workflow["4"]["inputs"]["ckpt_name"] = "absent.safetensors"

    edit_workflow(candidate, mutate)
    found = objections(candidate, parent)

    by_text = {
        "class": next(o for o in found if "NoSuchDecoder" in o.message),
        "model": next(o for o in found if "absent.safetensors" in o.message),
    }
    assert "8" in by_text["class"].message
    assert "4" in by_text["model"].message
    assert SD15 in by_text["model"].message


def test_every_objection_arrives_in_one_round(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    def mutate(workflow: dict[str, Any]) -> None:
        workflow["3"]["inputs"]["seed"] = 7
        workflow["8"]["class_type"] = "NoSuchDecoder"
        workflow["4"]["inputs"]["ckpt_name"] = "absent.safetensors"
        workflow["10"] = {"class_type": "LoadImage", "inputs": {"image": "input/no.png"}}

    edit_workflow(candidate, mutate)

    assert len(objections(candidate, parent, **FROZEN_SEED)) == 4


def test_an_unreachable_comfyui_skips_only_the_live_catalog_objections(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    def mutate(workflow: dict[str, Any]) -> None:
        workflow["3"]["inputs"]["seed"] = 7
        workflow["8"]["class_type"] = "NoSuchDecoder"

    edit_workflow(candidate, mutate)
    plugin = make_plugin(fail=ComfyUnreachableError("down"))

    [found] = objections(candidate, parent, plugin=plugin, **FROZEN_SEED)

    assert "seed" in found.message


def test_a_graph_that_would_score_badly_draws_no_objection(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    def mutate(workflow: dict[str, Any]) -> None:
        workflow["6"]["inputs"]["text"] = "blurry, ugly, low quality, nothing"
        workflow["3"]["inputs"].update(steps=1, cfg=0.1)

    edit_workflow(candidate, mutate)
    plugin = make_plugin(FakeRunSource())

    assert objections(candidate, parent, plugin=plugin, **FROZEN_SEED) == []
