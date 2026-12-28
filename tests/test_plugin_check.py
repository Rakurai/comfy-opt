"""S2-R3, S2-R4: Check returns every local objection in one round and queries nothing live.

The parent and candidate trees are plain directories, as Optimus supplies them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.support.plugin import (
    FIXTURES,
    check_context,
    edit_workflow,
    make_plugin,
    workflow_project,
)

FROZEN_SEED: dict[str, Any] = {"frozen": [{"node_id": "3", "key": "seed"}]}
SEED = "156680208700286"


def trees(tmp_path: Path) -> tuple[Path, Path]:
    return workflow_project(tmp_path, "candidate"), workflow_project(tmp_path, "parent")


def objections(candidate: Path, parent: Path, **settings: Any) -> list[Any]:
    context = check_context(candidate, parent, **settings)
    return list(make_plugin().check("", context))


def test_an_empty_project_has_no_frozen_value_to_compare(tmp_path: Path) -> None:
    """The empty-project first edit: there is no basis, so a frozen setting objects to nothing."""
    candidate = workflow_project(tmp_path, "candidate")
    edit_workflow(candidate, lambda w: w["3"]["inputs"].update(seed=7))
    empty = tmp_path / "empty"
    empty.mkdir()

    assert objections(candidate, empty, **FROZEN_SEED) == []


def test_a_ui_export_at_workflow_json_points_to_the_builder_not_an_import_command(
    tmp_path: Path,
) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_bytes((FIXTURES / "t2i_ui.json").read_bytes())

    [found] = objections(candidate, parent)

    assert found.path == "workflow.json"
    assert "first change" in found.message
    assert "clo change" in found.message
    assert "comfy-opt import" not in found.message


@pytest.mark.parametrize("content", ["[]", '{"3": {"class_type": "KSampler"}}'])
def test_a_workflow_that_is_no_graph_of_nodes_with_inputs_is_one_objection(
    tmp_path: Path, content: str
) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_text(content)

    [found] = objections(candidate, parent)

    assert found.path == "workflow.json"


def test_two_changed_frozen_inputs_arrive_in_one_round(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    edit_workflow(candidate, lambda w: w["3"]["inputs"].update(seed=7, steps=1))

    found = objections(
        candidate,
        parent,
        frozen=[{"node_id": "3", "key": "seed"}, {"node_id": "3", "key": "steps"}],
    )

    assert len(found) == 2
    assert {objection.path for objection in found} == {"workflow.json"}
    [seed] = [objection for objection in found if "seed" in objection.message]
    [steps] = [objection for objection in found if "steps" in objection.message]
    assert "3" in seed.message
    assert SEED in seed.message
    assert "3" in steps.message
    assert "20" in steps.message


def test_a_locally_valid_candidate_draws_no_objection_whatever_is_installed(
    tmp_path: Path,
) -> None:
    candidate, parent = trees(tmp_path)

    def mutate(workflow: dict[str, Any]) -> None:
        workflow["8"]["class_type"] = "NoSuchDecoder"
        workflow["4"]["inputs"]["ckpt_name"] = "absent.safetensors"

    edit_workflow(candidate, mutate)

    assert objections(candidate, parent, **FROZEN_SEED) == []


def test_no_credential_from_settings_appears_in_an_objection(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    [found] = objections(candidate, parent, api_key="sk-SETTINGS-SECRET")

    assert "api_key" in found.message
    assert "sk-SETTINGS-SECRET" not in found.message
