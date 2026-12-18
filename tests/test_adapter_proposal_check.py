"""Optimus's opening hook and Check hook, run against real targets and real `git diff` output.

`prompt_fragment` gives the experimenter ComfyUI guidance. `check` receives the candidate's diff
against the measured parent and the run's working policy snapshot, and objects to a proposal that
changes a frozen input or an input a bound reference upload would overwrite. The effective value
of an input is what assembly gives ComfyUI: a goal pin over a surface value over the template.
Objections name the node and key and never carry workflow content. The adapter is loaded through
optimus's registry; nothing here renders, so a rejected proposal consuming no render belongs to
the installed loop checks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.support.adapter import optimus_context
from tests.support.checks import add_image_loader, fresh_target, write_goal
from tests.support.proposals import (
    bind_reference,
    commit_parent,
    drop_surface_key,
    edit_template,
    freeze,
    mentions,
    objections,
    set_surface,
)

pytestmark = pytest.mark.usefixtures("isolated_git")

NEW_PROMPT = "a distinctive replacement prompt about lighthouses"
OLD_PROMPT = "beautiful scenery nature glass bottle landscape"


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return fresh_target(tmp_path)


def loaded_adapter(target: Path) -> Any:
    from clo.adapters.registry import load_adapter

    context = optimus_context(target)
    return load_adapter(context.manifest, context.policy)


# The opening hook


def test_the_opening_hook_gives_comfyui_guidance_without_persona_framing(target: Path) -> None:
    fragment = loaded_adapter(target).prompt_fragment()

    assert "template.json" in fragment
    assert "surfaces/" in fragment
    assert "You are" not in fragment


# Frozen inputs


def test_a_value_edit_to_a_frozen_input_through_a_surface_is_refused_without_its_content(
    target: Path,
) -> None:
    freeze(target, ("6", "text"))
    commit_parent(target)
    set_surface(target, "prompts.yaml", "6", text=NEW_PROMPT)

    found = objections(target)

    assert len(found) == 1
    assert "6" in found[0] and "text" in found[0] and "frozen" in found[0]
    assert NEW_PROMPT not in found[0] and OLD_PROMPT not in found[0]


def test_every_frozen_change_of_a_proposal_is_reported_together(target: Path) -> None:
    freeze(target, ("3", "cfg"), ("3", "steps"))
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", cfg=11, steps=40)

    found = objections(target)

    assert len(mentions(found, "3", "cfg")) == 1
    assert len(mentions(found, "3", "steps")) == 1


def test_rewiring_a_frozen_connection_in_the_template_is_refused(target: Path) -> None:
    freeze(target, ("3", "positive"))
    commit_parent(target)
    edit_template(target, lambda t: t["3"]["inputs"].update(positive=["7", 0]))

    found = objections(target)

    assert len(mentions(found, "3", "positive")) == 1


def test_removing_a_frozen_input_is_refused(target: Path) -> None:
    freeze(target, ("3", "cfg"))
    commit_parent(target)
    edit_template(target, lambda t: t["3"]["inputs"].pop("cfg"))
    drop_surface_key(target, "sampler.yaml", "3", "cfg")

    found = objections(target)

    assert len(mentions(found, "3", "cfg")) == 1


def test_a_template_edit_that_changes_the_effective_value_of_a_frozen_input_is_refused(
    target: Path,
) -> None:
    freeze(target, ("3", "cfg"))
    commit_parent(target)
    drop_surface_key(target, "sampler.yaml", "3", "cfg")
    edit_template(target, lambda t: t["3"]["inputs"].update(cfg=9))

    assert len(mentions(objections(target), "3", "cfg")) == 1


def test_a_frozen_input_is_compared_with_the_measured_parent_not_the_first_commit(
    target: Path,
) -> None:
    set_surface(target, "sampler.yaml", "3", steps=30)
    freeze(target, ("3", "steps"))
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", steps=20)

    assert len(mentions(objections(target), "3", "steps")) == 1


def test_a_proposal_leaving_the_frozen_value_of_an_advanced_parent_in_place_passes(
    target: Path,
) -> None:
    set_surface(target, "sampler.yaml", "3", steps=30)
    freeze(target, ("3", "steps"))
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", cfg=11)

    assert objections(target) == []


def test_the_run_working_policy_decides_not_the_policy_committed_in_the_target(
    target: Path,
) -> None:
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", cfg=11)
    working = {"tuning": {"frozen": [{"node_id": "3", "key": "cfg"}]}}

    assert len(mentions(objections(target, platform_policy=working), "3", "cfg")) == 1
    assert objections(target) == []


def test_a_goal_pin_keeps_its_precedence_over_an_edit_to_the_pinned_frozen_input(
    target: Path,
) -> None:
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "seed", "value": 7}])
    freeze(target, ("3", "seed"))
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", seed=99)

    assert objections(target) == []


def test_a_proposal_that_leaves_every_frozen_input_alone_passes(target: Path) -> None:
    freeze(target, ("3", "cfg"), ("6", "text"))
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", steps=35)
    edit_template(target, lambda t: t["5"]["inputs"].update(width=768))

    assert objections(target) == []


# Bound reference images


def bound_target(target: Path) -> None:
    add_image_loader(target)
    bind_reference(target)


def test_an_edit_to_a_bound_image_input_is_refused_because_the_upload_supplies_the_image(
    target: Path,
) -> None:
    bound_target(target)
    commit_parent(target)
    set_surface(target, "misc.yaml", "10", image="another.png")

    found = objections(target)

    assert len(found) == 1
    assert "10" in found[0] and "image" in found[0] and "upload" in found[0]
    assert "another.png" not in found[0] and "example.png" not in found[0]


def test_an_edit_to_the_image_input_through_the_template_is_refused_the_same_way(
    target: Path,
) -> None:
    bound_target(target)
    commit_parent(target)
    drop_surface_key(target, "misc.yaml", "10", "image")
    edit_template(target, lambda t: t["10"]["inputs"].update(image="another.png"))

    assert len(mentions(objections(target), "10", "image")) == 1


def test_an_unbound_image_loader_stays_editable(target: Path) -> None:
    add_image_loader(target)
    write_goal(target, input_slots=[{"name": "reference", "node_id": "10"}])
    commit_parent(target)
    set_surface(target, "misc.yaml", "10", image="another.png")

    assert objections(target) == []


def test_a_bound_target_still_accepts_edits_to_other_inputs(target: Path) -> None:
    bound_target(target)
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", cfg=11)

    assert objections(target) == []


def test_a_policy_freeze_and_a_bound_image_are_both_reported_for_one_proposal(
    target: Path,
) -> None:
    bound_target(target)
    freeze(target, ("3", "cfg"))
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", cfg=11)
    set_surface(target, "misc.yaml", "10", image="another.png")

    found = objections(target)

    assert len(mentions(found, "3", "cfg")) == 1
    assert len(mentions(found, "10", "image")) == 1
