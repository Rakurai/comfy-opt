"""The scaffold check, reference planning, assembly and the run read the workflow's declarations.

`workflow-inputs.yaml` declares the slots and pins of a workflow that has no goal, and a scored
project may hold them there too. Each consumer reads them through the one shared reader, so a
goal-free workflow and a goal-based one resolve the same pinned zero and the same bound image,
and a file that is malformed or conflicts with the goal is reported by name. Nothing is rendered;
the scripted run source stands in for ComfyUI.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from comfy_opt.core.assembler import assemble_target
from comfy_opt.core.checks import check_target
from comfy_opt.core.references import plan_references
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.runner import ReplicaSettings, run_evaluation
from tests.support.checks import (
    add_image_loader,
    edit_surface,
    fresh_target,
    place_image,
    write_bindings,
    write_goal,
    write_workflow_inputs,
    write_yaml,
)
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")

SLOT = ("subject", "10")
ZERO = ("3", "seed", 0)
IMAGE = "input/ref.png"
ONE_REPLICA = ReplicaSettings(count=1, chain_seed=0, run_identity="evaluate")


def goal_free(tmp_path: Path, *, pins: bool = True) -> Path:
    """A target with no `goal.yaml`; its slot and optional pin are in `workflow-inputs.yaml`."""
    target = fresh_target(tmp_path)
    (target / "goal.yaml").unlink()
    add_image_loader(target, "10")
    write_workflow_inputs(target, slots=[SLOT], pins=[ZERO] if pins else [])
    return target


def bind(target: Path) -> None:
    write_bindings(target, ("subject", IMAGE, "the subject to match"))
    place_image(target, IMAGE)


def test_a_goal_free_workflow_assembles_with_its_declared_pin(tmp_path: Path) -> None:
    target = goal_free(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"seed": 42}))

    seed = assemble_target(target)["3"]["inputs"]["seed"]

    assert seed == 0
    assert type(seed) is int  # a literal zero, neither dropped nor read as false


def test_a_goal_free_workflow_plans_the_image_bound_to_its_declared_slot(tmp_path: Path) -> None:
    target = goal_free(tmp_path)
    bind(target)

    [plan] = plan_references(target)

    assert (plan.slot, plan.node_id, plan.image) == ("subject", "10", IMAGE)
    assert plan.sha256 == hashlib.sha256((target / IMAGE).read_bytes()).hexdigest()


def test_a_run_holds_the_declared_zero_seed_and_uploads_the_bound_image(tmp_path: Path) -> None:
    target = goal_free(tmp_path)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"seed": 42}))
    write_bindings(target, ("subject", IMAGE, "the subject to match"))
    place_image(target, IMAGE)
    (target / IMAGE).write_bytes(png_bytes(4, 4))
    source = FakeRunSource()

    run = RunDirectory.create(tmp_path / "root", "r1")
    evidence = run_evaluation(target, source, run, ONE_REPLICA)

    [graph] = source.submitted
    assert graph["3"]["inputs"]["seed"] == 0
    assert type(graph["3"]["inputs"]["seed"]) is int
    assert evidence.replicas[0].seeds == {"3.seed": 0}
    [uploaded] = evidence.references
    assert (uploaded.slot, uploaded.node_id) == ("subject", "10")
    assert graph["10"]["inputs"]["image"] == uploaded.uploaded_as
    assert uploaded.sha256 == hashlib.sha256(png_bytes(4, 4)).hexdigest()


def test_the_scaffold_check_accepts_declarations_made_in_the_inputs_file(tmp_path: Path) -> None:
    target = goal_free(tmp_path)
    write_goal(target)  # a scored project that declares its slot and pin in the inputs file
    bind(target)

    assert check_target(target) == ()


def test_the_scaffold_check_names_the_inputs_file_for_a_slot_it_declares_unbound(
    tmp_path: Path,
) -> None:
    target = goal_free(tmp_path)
    write_goal(target)

    [finding] = check_target(target)

    assert finding.rule == "slot_unbound"
    assert finding.target.file == "workflow-inputs.yaml"


def test_the_scaffold_check_names_the_inputs_file_for_a_pin_or_slot_the_template_lacks(
    tmp_path: Path,
) -> None:
    target = goal_free(tmp_path)
    write_goal(target)
    write_workflow_inputs(target, slots=[("subject", "99")], pins=[("98", "seed", 0)])
    bind(target)

    findings = {f.rule: f.target.file for f in check_target(target)}

    assert findings == {
        "pin_node_unknown": "workflow-inputs.yaml",
        "slot_node_unknown": "workflow-inputs.yaml",
    }


def test_the_scaffold_check_still_names_the_goal_for_declarations_made_there(
    tmp_path: Path,
) -> None:
    target = fresh_target(tmp_path)
    write_goal(
        target,
        input_slots=[{"name": "subject", "node_id": "99"}],
        pinned_inputs=[{"node_id": "98", "key": "seed", "value": 0}],
    )
    write_bindings(target, ("subject", IMAGE, "p"))
    place_image(target, IMAGE)

    findings = {f.rule: f.target.file for f in check_target(target)}

    assert findings == {"pin_node_unknown": "goal.yaml", "slot_node_unknown": "goal.yaml"}


def test_the_scaffold_check_reports_a_malformed_inputs_file_and_skips_what_depends_on_it(
    tmp_path: Path,
) -> None:
    target = goal_free(tmp_path)
    write_goal(target)
    write_yaml(target / "workflow-inputs.yaml", {"input_slots": [], "axes": []})
    write_bindings(target, ("ghost", "input/gone.png", "p"))

    [finding] = check_target(target)

    assert finding.rule == "workflow_inputs_invalid"
    assert finding.target.file == "workflow-inputs.yaml"


def test_the_scaffold_check_reports_a_kind_declared_in_both_files_as_one_error(
    tmp_path: Path,
) -> None:
    target = goal_free(tmp_path)
    write_goal(target, input_slots=[{"name": "subject", "node_id": "10"}])

    [finding] = check_target(target)

    assert finding.rule == "workflow_inputs_invalid"
    assert "workflow-inputs.yaml" in finding.message and "goal.yaml" in finding.message
