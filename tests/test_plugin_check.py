"""S2-R3, S2-R4: Check returns every local objection in one round and queries nothing live.

The parent and candidate trees are plain directories, as Optimus supplies them.
"""

from __future__ import annotations

import errno
import os
import socket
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
LOADER = {"class_type": "LoadImage", "inputs": {"image": "no.png"}}


def trees(tmp_path: Path) -> tuple[Path, Path]:
    return workflow_project(tmp_path, "candidate"), workflow_project(tmp_path, "parent")


def objections(candidate: Path, parent: Path, **settings: Any) -> list[Any]:
    context = check_context(candidate, parent, **settings)
    return list(make_plugin().check("", context))


def test_an_unchanged_tree_passes(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    assert objections(candidate, parent, **FROZEN_SEED) == []


def test_a_changed_frozen_input_names_file_node_input_and_the_value_to_restore(
    tmp_path: Path,
) -> None:
    candidate, parent = trees(tmp_path)
    edit_workflow(candidate, lambda w: w["3"]["inputs"].update(seed=7))

    [found] = objections(candidate, parent, **FROZEN_SEED)

    assert found.path == "workflow.json"
    assert "3" in found.message
    assert "seed" in found.message
    assert SEED in found.message


def test_a_parent_without_a_readable_workflow_has_nothing_to_compare(tmp_path: Path) -> None:
    candidate = workflow_project(tmp_path, "candidate")
    edit_workflow(candidate, lambda w: w["3"]["inputs"].update(seed=7))
    absent = tmp_path / "absent"
    absent.mkdir()
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "workflow.json").write_text("{not json")

    assert objections(candidate, absent, **FROZEN_SEED) == []
    assert objections(candidate, broken, **FROZEN_SEED) == []


def test_a_loader_naming_a_supplied_image_draws_no_objection(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    edit_workflow(candidate, lambda w: w.update({"10": LOADER}))

    assert objections(candidate, parent) == []


def test_a_starting_workflow_is_the_basis_for_frozen_inputs(tmp_path: Path) -> None:
    candidate, starting = trees(tmp_path)
    edit_workflow(starting, lambda w: w["3"]["inputs"].update(seed=11))

    [found] = objections(candidate, starting, **FROZEN_SEED)

    assert "11" in found.message
    assert SEED in found.message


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


def test_missing_workflow_reports_the_read_error(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    parent = workflow_project(tmp_path, "parent")

    [found] = objections(candidate, parent)

    assert found.path == "workflow.json"
    assert os.strerror(errno.ENOENT) in found.message


def test_an_unreadable_workflow_is_one_objection(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_text("{not json")

    [found] = objections(candidate, parent, **FROZEN_SEED)

    assert found.path == "workflow.json"


@pytest.mark.parametrize("content", ["[]", '{"3": {"class_type": "KSampler"}}'])
def test_a_workflow_that_is_no_graph_of_nodes_with_inputs_is_one_objection(
    tmp_path: Path, content: str
) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_text(content)

    [found] = objections(candidate, parent)

    assert found.path == "workflow.json"


def test_invalid_settings_are_an_objection_naming_the_key(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)

    [found] = objections(candidate, parent, frozenn=[])

    assert "frozenn" in found.message


def test_two_changed_frozen_inputs_arrive_in_one_round(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    edit_workflow(candidate, lambda w: w["3"]["inputs"].update(seed=7, steps=1))

    found = objections(
        candidate,
        parent,
        frozen=[{"node_id": "3", "key": "seed"}, {"node_id": "3", "key": "steps"}],
    )

    assert len(found) == 2
    assert any("seed" in objection.message for objection in found)
    assert any("steps" in objection.message for objection in found)


def test_invalid_settings_and_an_unreadable_workflow_arrive_together(tmp_path: Path) -> None:
    candidate, parent = trees(tmp_path)
    (candidate / "workflow.json").write_text("{not json")

    found = objections(candidate, parent, frozenn=[])

    assert len(found) == 2


def test_with_every_live_service_unreachable_the_local_objections_still_arrive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("check opened a connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    candidate, parent = trees(tmp_path)
    edit_workflow(candidate, lambda w: (w["3"]["inputs"].update(seed=7), w.update({"10": LOADER})))

    found = objections(candidate, parent, **FROZEN_SEED)

    assert len(found) == 1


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
