"""Reference slots and pinned controls declared by the workflow, with no goal and no assessment.

`workflow-inputs.yaml` sits beside `bindings.yaml` and declares what the workflow's inputs are:
the image slots and the pinned controls. A workflow that is only being prepared and rendered
needs no `goal.yaml`, so these cases start from the goal-free tint workflow and check what an
operator or a scripted search can observe through the existing entry points: inspection, the
prepared candidate, the offline literal edit and the materialized graph. The recorded catalog and
the scripted service stand in for ComfyUI, and nothing is rendered.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import SetControl, inspect_version, prepare_change
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.directed_run import Refusal, approve, materialize
from tests.support.checks import (
    add_image_loader,
    add_node,
    place_image,
    write_bindings,
    write_goal,
    write_workflow_inputs,
    write_yaml,
)
from tests.support.detached import detached, prepare, write_literal
from tests.support.execution import REFERENCE_BYTES, TINT, Driver, Ids
from tests.support.proposals import commit_parent, mentions, objections, set_surface
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

SLOT = ("subject", "11")
ZERO = ("3", "seed", 0)
IMAGE = "input/ref.png"
DIGEST = hashlib.sha256(REFERENCE_BYTES).hexdigest()
IDS = Ids()
CFG_7 = SetControl(node_id="3", key="cfg", value=7)
FILE = "workflow-inputs.yaml"


@pytest.fixture
def driver(tmp_path: Path) -> Driver:
    """A tint workflow with no `goal.yaml`, whose slot "subject" (image loader 11) is not yet
    bound and whose sampler seed is pinned at zero, both declared in `workflow-inputs.yaml`."""
    driver = Driver(tmp_path, reference=False)
    assert not (driver.target / "goal.yaml").exists()
    add_image_loader(driver.target, "11")
    write_workflow_inputs(driver.target, slots=[SLOT], pins=[ZERO])
    commit_parent(driver.target)
    return driver


def bind(project: Path, *, in_git: bool = True) -> None:
    """Bind the slot to `IMAGE`, committed with the project unless `in_git` is false."""
    write_bindings(project, ("subject", IMAGE, "the subject to match"))
    if in_git:
        place_image(project)
    commit_parent(project)
    if not in_git:
        place_image(project)


def terms(driver: Driver, **changes: Any) -> dict[str, Any]:
    """The approved terms: the pinned seed of zero, unless `changes` say otherwise."""
    return {**IDS.kwargs(), **driver.request(), "seeds": ({"3.seed": 0},), **changes}


# Inspecting before the image is available, and after


def test_an_unbound_slot_is_shown_apart_from_a_missing_resource_and_binding_it_keeps_the_rest(
    driver: Driver, tmp_path: Path
) -> None:
    project, service = driver.target, driver.service
    service.checkpoints = ("another.safetensors",)

    unbound = inspect_version(project, service)

    assert {(b.kind, b.node_id, b.slot, b.key) for b in unbound.blockers} == {
        ("missing_image", "11", "subject", None),
        ("missing_resource", "4", None, "ckpt_name"),
    }
    assert unbound.inputs == {}
    seed = unbound.node("3").control("seed")
    assert (seed.value, seed.pinned) == (0, True)
    assert type(seed.value) is int  # a zero, neither dropped nor read as false

    bind(project)
    bound = inspect_version(project, service)

    assert [b.kind for b in bound.blockers] == ["missing_resource"]
    assert bound.inputs == {"subject": DIGEST}
    assert bound.purposes == {"subject": "the subject to match"}
    assert bound.node("3").control("seed") == seed
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "--quiet", str(project), str(clone))
    assert inspect_version(clone, service) == bound


def test_a_historical_version_is_prepared_by_its_own_declarations_whatever_main_now_says(
    driver: Driver,
) -> None:
    project, service = driver.target, driver.service
    bind(project)
    base = git(project, "rev-parse", "HEAD")
    known = dict(inspect_version(project, service).inputs)
    write_workflow_inputs(project, slots=[("texture", "11")], pins=[("3", "seed", 5)])
    write_bindings(project, ("texture", IMAGE, "another reading of the image"))
    commit_parent(project)

    with detached(project, start=base) as checkout:
        inspected = inspect_version(checkout, service)
        prepared = prepare(checkout, service, project, scope=(), inputs=known)

    assert inspected.revision == base
    assert inspected.inputs == {"subject": DIGEST}
    assert prepared.candidate.base == base
    assert prepared.candidate.objections == () and prepared.candidate.blockers == ()
    assert prepared.candidate.difference.controls == ()
    assert [(r.slot, r.node_id) for r in prepared.references] == [("subject", "11")]
    assert [(p.node_id, p.key, p.value) for p in prepared.pins] == [ZERO]
    assert prepared.graph["3"]["inputs"]["seed"] == 0


# The sources of declarations


def test_pins_in_a_goal_and_slots_in_the_inputs_file_are_both_in_force(driver: Driver) -> None:
    write_goal(driver.target, pinned_inputs=[{"node_id": "3", "key": "cfg", "value": 6.5}])
    write_workflow_inputs(driver.target, slots=[SLOT])
    commit_parent(driver.target)

    inspection = inspect_version(driver.target, driver.service)

    assert [(b.kind, b.slot) for b in inspection.blockers] == [("missing_image", "subject")]
    cfg = inspection.node("3").control("cfg")
    assert (cfg.value, cfg.pinned) == (6.5, True)


VALID: dict[str, Any] = {
    "input_slots": [{"name": "subject", "node_id": "11"}],
    "pinned_inputs": [{"node_id": "3", "key": "seed", "value": 0}],
}
BOTH = [FILE, "goal.yaml"]


@pytest.mark.parametrize(
    ("document", "goal", "named"),
    [
        pytest.param({**VALID, "axes": []}, {}, [FILE], id="unknown_key"),
        pytest.param(
            {**VALID, "input_slots": [*VALID["input_slots"], {"name": "subject", "node_id": "20"}]},
            {},
            [FILE],
            id="repeated_slot_name",
        ),
        pytest.param(
            {**VALID, "pinned_inputs": [*VALID["pinned_inputs"], VALID["pinned_inputs"][0]]},
            {},
            [FILE],
            id="repeated_pin",
        ),
        pytest.param(
            VALID,
            {"input_slots": [{"name": "reference", "node_id": "11"}]},
            BOTH,
            id="slots_also_in_goal",
        ),
        pytest.param(
            VALID,
            {"pinned_inputs": [{"node_id": "3", "key": "seed", "value": 7}]},
            BOTH,
            id="pins_also_in_goal",
        ),
    ],
)
def test_declarations_that_are_malformed_or_made_in_two_places_are_refused_by_file(
    driver: Driver, document: dict[str, Any], goal: dict[str, Any], named: list[str]
) -> None:
    write_yaml(driver.target / FILE, document)
    if goal:
        write_goal(driver.target, **goal)
    commit_parent(driver.target)

    with pytest.raises(ComfyOptError) as raised:
        inspect_version(driver.target, driver.service)

    assert all(name in raised.value.message for name in named)


def test_node_and_key_names_are_opaque_so_one_dotted_pair_is_not_another(driver: Driver) -> None:
    add_node(driver.target, "a.b", "ImageTint", {"c": 1})
    add_node(driver.target, "a", "ImageTint", {"b.c": 2})
    write_workflow_inputs(
        driver.target, slots=[SLOT], pins=[ZERO, ("a.b", "c", 0), ("a", "b.c", 9)]
    )
    commit_parent(driver.target)

    inspection = inspect_version(driver.target, driver.service)

    pinned = [inspection.node("a.b").control("c"), inspection.node("a").control("b.c")]
    assert [(control.value, control.pinned) for control in pinned] == [(0, True), (9, True)]


# A proposal has no authority over the declarations


REWRITES: dict[str, tuple[list[tuple[str, str]], list[tuple[str, str, Any]]]] = {
    "pin_changed": ([SLOT], [("3", "seed", 3)]),
    "pin_dropped": ([SLOT], []),
    "slot_moved": ([("subject", "20")], [ZERO]),
    "slot_dropped": ([], [ZERO]),
}


@pytest.mark.parametrize("rewrite", [*REWRITES, "file_deleted"])
def test_a_proposal_cannot_rewrite_the_declared_slots_or_pins_under_a_broad_grant(
    driver: Driver, rewrite: str
) -> None:
    project = driver.target
    bind(project)
    if rewrite == "file_deleted":
        (project / FILE).unlink()
    else:
        slots, pins = REWRITES[rewrite]
        write_workflow_inputs(project, slots=slots, pins=pins)

    candidate = prepare_change(project, driver.service, scope=("3", "11", "20"))

    assert mentions(candidate.objections, FILE)
    assert not candidate.ready


@pytest.mark.parametrize(
    ("edit", "refusal"),
    [
        pytest.param(SetControl(node_id="3", key="seed", value=5), FILE, id="other_than_the_pin"),
        pytest.param(
            SetControl(node_id="11", key="image", value="other.png"),
            "bound reference",
            id="bound_image",
        ),
        pytest.param(SetControl(node_id="3", key="seed", value=0), None, id="the_pinned_zero"),
    ],
)
def test_an_exact_edit_cannot_overwrite_a_pin_or_a_bound_image_and_is_refused_before_any_write(
    driver: Driver, edit: SetControl, refusal: str | None
) -> None:
    bind(driver.target)

    with detached(driver.target) as checkout:
        found = write_literal(checkout, scope=("3", "11"), edits=[edit])

        assert git(checkout, "status", "--porcelain") == ""  # refused, or already as pinned
    if refusal is None:
        assert found == ()
    else:
        assert mentions(found, refusal)
        assert not mentions(found, "goal")  # there is no goal to point at
    assert driver.service.uploads == [] and driver.service.enqueue_calls == 0


def test_the_scripted_check_and_the_candidate_agree_on_an_edit_of_a_bound_image(
    driver: Driver,
) -> None:
    project = driver.target
    write_goal(project)  # a scored project that gained its reference slot through the inputs file
    bind(project)
    set_surface(project, "misc.yaml", "11", image="other.png")

    assert mentions(objections(project), "node 11", "image")
    candidate = prepare_change(project, driver.service, scope=("11",))
    assert mentions(candidate.objections, "node 11", "image")


# A permitted change keeps what is protected


def test_a_literal_and_an_equivalent_file_edit_prepare_alike_and_keep_the_protected_settings(
    driver: Driver,
) -> None:
    project, service = driver.target, driver.service
    bind(project, in_git=False)  # the image is in the project alone
    declared = (project / FILE).read_bytes()
    asked: dict[str, Any] = {"scope": ("3",), "inputs": {"subject": DIGEST}}

    with detached(project) as by_literal, detached(project) as by_file:
        assert write_literal(by_literal, scope=("3",), edits=[CFG_7]) == ()
        set_surface(by_file, "sampler.yaml", "3", cfg=7)  # the same change, as an SDK writes it
        literal = prepare(by_literal, service, project, **asked)
        edited = prepare(by_file, service, project, **asked)
        for checkout in (by_literal, by_file):
            assert (checkout / FILE).read_bytes() == declared

    changes = literal.candidate.difference.controls
    assert [(c.node_id, c.key, c.before, c.after) for c in changes] == [("3", "cfg", 8, 7)]
    assert literal.candidate.objections == () and literal.candidate.blockers == ()
    assert literal == edited
    assert literal.graph["3"]["inputs"]["seed"] == 0
    assert [(r.slot, r.content) for r in literal.references] == [("subject", REFERENCE_BYTES)]


def test_the_pinned_zero_and_the_reviewed_image_are_what_materialization_holds_on_a_repeat(
    driver: Driver,
) -> None:
    bind(driver.target)
    wanted = terms(driver)
    approval = approve(driver.candidate(), **wanted)

    made = materialize(driver.target, driver.service, approval, edits=(TINT,), **wanted)
    again = materialize(driver.target, driver.service, approval, edits=(TINT,), **wanted)

    assert made.graph["3"]["inputs"]["seed"] == 0
    assert type(made.graph["3"]["inputs"]["seed"]) is int
    assert made.graph["20"]["inputs"]["strength"] == 0.15
    assert [(c.node_id, c.key) for c in made.difference.controls] == [("20", "strength")]
    (upload,) = made.uploads
    assert (upload.slot, upload.node_id, upload.content) == ("subject", "11", REFERENCE_BYTES)
    assert again == made
    assert git(driver.target, "status", "--porcelain") == ""
    assert driver.service.uploads == [] and driver.service.enqueue_calls == 0


def test_an_approved_seed_cannot_replace_the_pin_and_nothing_is_uploaded(driver: Driver) -> None:
    bind(driver.target)
    wanted = terms(driver, seeds=({"3.seed": 42},))
    approval = approve(driver.candidate(), **wanted)

    with pytest.raises(Refusal) as raised:
        materialize(driver.target, driver.service, approval, edits=(TINT,), **wanted)

    assert mentions(raised.value.objections, "3.seed")
    assert not mentions(raised.value.objections, "goal")
    assert driver.service.uploads == [] and driver.service.enqueue_calls == 0


def test_moving_the_pins_to_the_goal_unchanged_is_still_a_rewrite_of_the_declaring_file(
    driver: Driver,
) -> None:
    project = driver.target
    bind(project)
    write_workflow_inputs(project, slots=[SLOT], pins=[])
    write_goal(project, pinned_inputs=[{"node_id": "3", "key": "seed", "value": 0}])

    candidate = prepare_change(project, driver.service, scope=("3", "11"))

    assert mentions(candidate.objections, "moved", FILE, "goal.yaml")
    assert not candidate.ready


def test_a_change_only_to_the_inputs_file_is_a_rewrite_of_it(driver: Driver) -> None:
    project = driver.target
    bind(project)
    declared = (project / FILE).read_text()
    (project / FILE).write_text("# a note, no declaration changed\n" + declared)

    candidate = prepare_change(project, driver.service, scope=())

    assert mentions(candidate.objections, FILE)
    assert not candidate.ready
