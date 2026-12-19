"""The workflow file's graph helpers: its hash, its outputs and the images it names."""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from comfy_opt.core.workflow_file import (
    expected_outputs,
    graph_sha256,
    read_workflow,
    wire_images,
)
from tests.support.checks import add_image_loader, fresh_target
from tests.support.ui import load_fixture

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_an_untouched_project_reads_as_its_workflow(tmp_path: Path) -> None:
    assert read_workflow(fresh_target(tmp_path)) == load_fixture("t2i_api_expected.json")


def test_the_hash_is_of_the_canonical_graph_and_tracks_every_change() -> None:
    graph = {"1": {"class_type": "A", "inputs": {"x": 1, "y": "z"}}}
    reordered = {"1": {"inputs": {"y": "z", "x": 1}, "class_type": "A"}}
    changed = {"1": {"class_type": "A", "inputs": {"x": 2, "y": "z"}}}

    assert graph_sha256(graph) == graph_sha256(reordered)
    assert graph_sha256(graph) != graph_sha256(changed)
    assert len(graph_sha256(graph)) == 64


def test_the_expected_outputs_are_the_save_image_nodes_in_graph_order(tmp_path: Path) -> None:
    graph = read_workflow(fresh_target(tmp_path))
    graph["20"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0]}}
    graph["21"] = {"class_type": "PreviewImage", "inputs": {"images": ["8", 0]}}

    assert expected_outputs(graph) == ("9", "20")


def test_wiring_an_image_sets_the_loader_image_on_a_copy(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    graph = read_workflow(target)

    wired = wire_images(graph, {"10": "stored-ref.png"})

    assert wired["10"]["inputs"]["image"] == "stored-ref.png"
    assert graph["10"]["inputs"]["image"] == "example.png"
    assert {k: v for k, v in wired.items() if k != "10"} == {
        k: v for k, v in graph.items() if k != "10"
    }


def test_an_unreadable_workflow_raises_a_declared_code(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "workflow.json").write_text("{not json")

    with pytest.raises(ComfyOptError) as raised:
        read_workflow(target)

    assert raised.value.code == "invalid_workflow"
    assert raised.value.code in ERROR_CODES
