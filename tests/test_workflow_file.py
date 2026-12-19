"""The workflow file's graph helpers: its hash, its outputs and the images it names."""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.workflow_file import (
    expected_outputs,
    read_workflow,
)
from tests.support.checks import fresh_target

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_the_expected_outputs_are_the_save_image_nodes_in_graph_order(tmp_path: Path) -> None:
    graph = read_workflow(fresh_target(tmp_path))
    graph["20"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0]}}
    graph["21"] = {"class_type": "PreviewImage", "inputs": {"images": ["8", 0]}}

    assert expected_outputs(graph) == ("9", "20")
