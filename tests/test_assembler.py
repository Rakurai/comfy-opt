"""R1: the assembler merges surfaces into the template and substitutes trusted references.

The expected graphs are written by hand from `fixtures/t2i_api_expected.json` (node 6 is the
positive prompt, node 3 the sampler with seed 156680208700286, node 9 the only `SaveImage`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.assembler import (
    assemble_target,
    expected_outputs,
    graph_sha256,
    seed_inputs,
    wire_references,
)
from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from tests.support.checks import (
    SECRET,
    add_image_loader,
    edit_surface,
    fresh_target,
    write_goal,
    write_sidecar,
)
from tests.support.ui import load_fixture

pytestmark = pytest.mark.usefixtures("isolated_git")


def template_of(target: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((target / "template.json").read_text())
    return loaded


def test_an_untouched_target_assembles_to_its_template(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    assert assemble_target(target) == load_fixture("t2i_api_expected.json")


def test_assembly_is_byte_identical_for_unchanged_files(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    first, second = assemble_target(target), assemble_target(target)

    assert json.dumps(first) == json.dumps(second)
    assert graph_sha256(first) == graph_sha256(second)


def test_a_surface_value_overrides_the_template_by_node_id_and_key(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"steps": 33, "cfg": 5.5}))

    graph = assemble_target(target)

    expected = load_fixture("t2i_api_expected.json")
    expected["3"]["inputs"].update({"steps": 33, "cfg": 5.5})
    assert graph == expected


def test_a_surface_entry_for_a_missing_node_or_a_connection_is_refused(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    missing = fresh_target(tmp_path / "a")
    edit_surface(missing, "misc.yaml", lambda doc: doc.update({"99": {"x": 1}}))
    connection = fresh_target(tmp_path / "b")
    edit_surface(connection, "sampler.yaml", lambda doc: doc["3"].update({"model": "x"}))

    for target in (missing, connection):
        with pytest.raises(ComfyOptError) as raised:
            assemble_target(target)
        assert raised.value.code == "invalid_template"
        assert raised.value.code in ERROR_CODES


def test_a_trusted_reference_is_replaced_by_the_sidecar_value(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(
        target,
        "prompts.yaml",
        lambda doc: doc["6"].update({"text": "a photo of {{hero}} on a beach, {{hero}} smiling"}),
    )
    write_sidecar(target, trusted_variables={"hero": SECRET})

    graph = assemble_target(target)

    assert graph["6"]["inputs"]["text"] == f"a photo of {SECRET} on a beach, {SECRET} smiling"
    assert SECRET not in json.dumps({k: v for k, v in graph.items() if k != "6"})


def test_a_substituted_value_is_not_scanned_again_for_references(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "{{a}}"}))
    write_sidecar(target, trusted_variables={"a": "{{b}}", "b": SECRET})

    assert assemble_target(target)["6"]["inputs"]["text"] == "{{b}}"


def test_an_unresolved_reference_is_refused_without_naming_any_value(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "{{missing}}"}))
    write_sidecar(target, trusted_variables={"other": SECRET})

    with pytest.raises(ComfyOptError) as raised:
        assemble_target(target)

    assert raised.value.code == "unresolved_reference"
    assert raised.value.code in ERROR_CODES
    assert "missing" in raised.value.message
    assert "6" in raised.value.message
    assert SECRET not in raised.value.message + json.dumps(raised.value.details)


def test_a_reference_with_no_sidecar_at_all_is_refused(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "{{hero}}"}))

    with pytest.raises(ComfyOptError) as raised:
        assemble_target(target)

    assert raised.value.code == "unresolved_reference"


def test_a_goal_pin_holds_over_the_surface_value(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "steps", "value": 12}])
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"steps": 33}))

    assert assemble_target(target)["3"]["inputs"]["steps"] == 12


def test_a_trusted_pin_takes_its_value_from_the_sidecar(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    write_goal(target, pinned_inputs=[{"node_id": "7", "key": "text", "trusted": True}])
    write_sidecar(target, pinned_input_values={"7": {"text": SECRET}})

    graph = assemble_target(target)

    assert graph["7"]["inputs"]["text"] == SECRET
    assert graph["6"]["inputs"]["text"] == "beautiful scenery nature glass bottle landscape"


def test_the_hash_is_of_the_canonical_graph_and_tracks_every_change() -> None:
    graph = {"1": {"class_type": "A", "inputs": {"x": 1, "y": "z"}}}
    reordered = {"1": {"inputs": {"y": "z", "x": 1}, "class_type": "A"}}
    changed = {"1": {"class_type": "A", "inputs": {"x": 2, "y": "z"}}}

    assert graph_sha256(graph) == graph_sha256(reordered)
    assert graph_sha256(graph) != graph_sha256(changed)
    assert len(graph_sha256(graph)) == 64


def test_seed_inputs_are_the_integer_seed_keys_as_the_graph_holds_them() -> None:
    graph = {
        "3": {"class_type": "KSampler", "inputs": {"seed": 42, "steps": 20, "model": ["4", 0]}},
        "5": {"class_type": "Noise", "inputs": {"Noise_Seed": 7, "rand_seed": 0}},
        "6": {"class_type": "X", "inputs": {"seed": ["3", 0], "noise_seed": True, "seeds": 1}},
    }

    assert seed_inputs(graph) == {"3.seed": 42, "5.Noise_Seed": 7, "5.rand_seed": 0}


def test_the_expected_outputs_are_the_save_image_nodes_in_graph_order(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    graph = assemble_target(target)
    graph["20"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0]}}
    graph["21"] = {"class_type": "PreviewImage", "inputs": {"images": ["8", 0]}}

    assert expected_outputs(graph) == ("9", "20")


def test_wiring_a_reference_sets_the_loader_image_on_a_copy(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    add_image_loader(target, "10")
    graph = assemble_target(target)

    wired = wire_references(graph, {"10": "stored-ref.png"})

    assert wired["10"]["inputs"]["image"] == "stored-ref.png"
    assert graph["10"]["inputs"]["image"] == "example.png"
    assert {k: v for k, v in wired.items() if k != "10"} == {
        k: v for k, v in graph.items() if k != "10"
    }
