"""Optimus's opening hook and Check hook, run against real targets and real `git diff` output.

`prompt_fragment` gives the experimenter ComfyUI guidance. `check` receives the candidate's diff
against the measured parent and the run's working policy snapshot, and objects to a proposal that
changes a frozen input or names a project image the project lacks. Objections name the node and
key and never carry workflow content. The adapter is loaded through optimus's registry; nothing
here renders, so a rejected proposal consuming no render belongs to the installed loop checks.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.support.adapter import optimus_context
from tests.support.checks import (
    add_image_loader,
    drop_input,
    fresh_target,
    set_input,
)
from tests.support.png import png_bytes
from tests.support.proposals import commit_parent, freeze, mentions, objections
from tests.support.targets import git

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

    assert "workflow.json" in fragment
    assert "surfaces" not in fragment
    assert "never change a seed to improve a score" in fragment
    assert "You are" not in fragment


# Frozen inputs


def test_a_value_edit_to_a_frozen_input_is_refused_without_its_content(target: Path) -> None:
    freeze(target, ("6", "text"))
    commit_parent(target)
    set_input(target, "6", text=NEW_PROMPT)

    found = objections(target)

    assert len(found) == 1
    assert "6" in found[0] and "text" in found[0] and "frozen" in found[0]
    assert NEW_PROMPT not in found[0] and OLD_PROMPT not in found[0]


def test_every_frozen_change_of_a_proposal_is_reported_together(target: Path) -> None:
    freeze(target, ("3", "cfg"), ("3", "steps"))
    commit_parent(target)
    set_input(target, "3", cfg=11, steps=40)

    found = objections(target)

    assert len(mentions(found, "3", "cfg")) == 1
    assert len(mentions(found, "3", "steps")) == 1


def test_rewiring_a_frozen_connection_is_refused(target: Path) -> None:
    freeze(target, ("3", "positive"))
    commit_parent(target)
    set_input(target, "3", positive=["7", 0])

    found = objections(target)

    assert len(mentions(found, "3", "positive")) == 1


def test_removing_a_frozen_input_is_refused(target: Path) -> None:
    freeze(target, ("3", "cfg"))
    commit_parent(target)
    drop_input(target, "3", "cfg")

    found = objections(target)

    assert len(mentions(found, "3", "cfg")) == 1


def test_a_frozen_input_is_compared_with_the_measured_parent_not_the_first_commit(
    target: Path,
) -> None:
    set_input(target, "3", steps=30)
    freeze(target, ("3", "steps"))
    commit_parent(target)
    set_input(target, "3", steps=20)

    assert len(mentions(objections(target), "3", "steps")) == 1


def test_a_proposal_leaving_the_frozen_value_of_an_advanced_parent_in_place_passes(
    target: Path,
) -> None:
    set_input(target, "3", steps=30)
    freeze(target, ("3", "steps"))
    commit_parent(target)
    set_input(target, "3", cfg=11)

    assert objections(target) == []


def test_the_run_working_policy_decides_not_the_policy_committed_in_the_target(
    target: Path,
) -> None:
    commit_parent(target)
    set_input(target, "3", cfg=11)
    working = {"tuning": {"frozen": [{"node_id": "3", "key": "cfg"}]}}

    assert len(mentions(objections(target, platform_policy=working), "3", "cfg")) == 1
    assert objections(target) == []


def test_a_proposal_that_leaves_every_frozen_input_alone_passes(target: Path) -> None:
    freeze(target, ("3", "cfg"), ("6", "text"))
    commit_parent(target)
    set_input(target, "3", steps=35)
    set_input(target, "5", width=768)

    assert objections(target) == []


def test_a_parent_without_a_workflow_leaves_nothing_to_compare_so_a_created_one_passes(
    target: Path,
) -> None:
    workflow = (target / "workflow.json").read_text()
    freeze(target, ("3", "cfg"))
    git(target, "rm", "--quiet", "workflow.json")
    commit_parent(target)
    (target / "workflow.json").write_text(workflow)
    git(target, "add", "--intent-to-add", "workflow.json")

    assert objections(target) == []


# Project images


def test_a_missing_project_image_is_an_objection(target: Path) -> None:
    add_image_loader(target, "10", "input/photo.png")
    commit_parent(target)
    set_input(target, "10", image="input/gone.png")

    found = objections(target)

    assert len(found) == 1
    assert "10" in found[0] and "image" in found[0] and "Glob" in found[0]
    assert "gone.png" not in found[0]


def test_an_existing_project_image_and_a_comfyui_input_name_are_not_objections(
    target: Path,
) -> None:
    add_image_loader(target, "10")
    add_image_loader(target, "11")
    commit_parent(target)
    (target / "input").mkdir()
    (target / "input" / "photo.png").write_bytes(png_bytes(4, 4))
    set_input(target, "10", image="input/photo.png")
    set_input(target, "11", image="already-on-the-server.png")

    assert objections(target) == []


# A UI-format export


def test_a_ui_format_workflow_is_refused_and_names_the_converter(target: Path) -> None:
    commit_parent(target)
    (target / "workflow.json").write_text(json.dumps({"nodes": [], "links": []}))

    found = objections(target)

    assert len(found) == 1
    assert "UI-format" in found[0] and "comfy-opt import" in found[0]
