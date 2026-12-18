"""Writing a constructed or restructured workflow into a supplied checkout, and reading it back.

Every check reads the written files through the ordinary domain readers (template, surfaces with
pins, workflow inputs, bindings) and never through the writer. The stored version is hand-built in
`tests.support.workflow_files`, so a writer that flattens its overrides or pins into the template
fails here. A refusal must leave every byte of the checkout as it was.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import SetControl, graph_difference, inspect_version
from comfy_opt.construction import (
    Choices,
    Draft,
    Edit,
    Insertion,
    Operation,
    Removal,
    Restructured,
    Selection,
    adapt,
    construct,
    restructure,
)
from comfy_opt.control_files import write_change
from comfy_opt.core.assembler import assemble_target
from comfy_opt.core.bindings import Binding, Bindings, load_bindings
from comfy_opt.core.template import read_template
from comfy_opt.core.workflow_inputs import read_declarations
from tests.support.construction import image_catalog, upstream
from tests.support.proposals import mentions
from tests.support.targets import commit_all, git, surface_files
from tests.support.workflow_files import (
    BLEND,
    CATALOG,
    COMPOSITION,
    GRAIN,
    IMAGES,
    MATCH,
    PALETTE,
    SAVE,
    TEXTURE,
    TINT,
    frozen_inputs,
    snapshot,
    stored_version,
    write,
)

MATCH_OP = Operation(
    "Match",
    "ColorMatch",
    connections={"image_ref": "Palette", "image_target": "Composition"},
    values={"method": "reinhard"},
)
BLEND_OP = Operation(
    "Blend",
    "ImageBlend",
    connections={"image1": "Match", "image2": "Texture"},
    values={"blend_mode": "soft_light"},
)
GRAIN_OP = Operation(
    "Grain", "LayerFilter: AddGrain", connections={"image": "Blend"}, values={"grain_power": 0.37}
)
RESULT_OP = Operation("Result", "SaveImage", connections={"images": "Grain"})
ROLES = ("Composition", "Palette", "Texture")


def three_input_draft(*, operations: tuple[Operation, ...] | None = None) -> Draft:
    chosen = operations or (MATCH_OP, BLEND_OP, GRAIN_OP, RESULT_OP)
    return construct(Choices(roles=ROLES, operations=chosen), image_catalog())


def empty_checkout(tmp_path: Path) -> Path:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    git(checkout, "init", "--quiet")
    return checkout


def granted(draft: Draft) -> set[str]:
    return set(draft.ids.values())


def test_a_draft_is_written_to_an_empty_checkout_and_reads_back_with_no_image(
    tmp_path: Path,
) -> None:
    checkout = empty_checkout(tmp_path)
    draft = three_input_draft()
    assert draft.objections == () and draft.unresolved == ()

    assert write(checkout, draft, scope=granted(draft)) == ()

    assert read_template(checkout) == draft.graph
    assert assemble_target(checkout) == draft.graph
    declared = read_declarations(checkout)
    assert declared.slots == draft.slots and declared.slots_file == "workflow-inputs.yaml"
    assert declared.pins == ()
    assert load_bindings(checkout).entries == ()
    assert {path.name for path in checkout.iterdir()} - {".git"} <= {
        "template.json",
        "surfaces",
        "workflow-inputs.yaml",
        "bindings.yaml",
    }
    save = draft.node_id("Result")
    for slot in draft.slots:
        assert slot.node_id in upstream(assemble_target(checkout), save)
    commit_all(checkout)
    inspection = inspect_version(checkout, image_catalog())
    assert inspection.outputs == (save,)
    assert sorted(b.slot or "" for b in inspection.blockers if b.kind == "missing_image") == sorted(
        ROLES
    )


def test_the_adjustable_grain_is_a_scalar_edit_of_the_written_version(tmp_path: Path) -> None:
    checkout = empty_checkout(tmp_path)
    draft = three_input_draft()
    assert write(checkout, draft, scope=granted(draft)) == ()
    commit_all(checkout)
    grain = draft.node_id("Grain")

    objections = write_change(
        checkout, scope={grain}, edits=[SetControl(node_id=grain, key="grain_power", value=0.6)]
    )

    assert objections == ()
    edited = copy.deepcopy(draft.graph)
    edited[grain]["inputs"]["grain_power"] = 0.6
    assert assemble_target(checkout) == edited


def test_bindings_supplied_after_a_saved_unbound_draft_are_written_by_slot_without_touching_images(
    tmp_path: Path,
) -> None:
    checkout = empty_checkout(tmp_path)
    draft = three_input_draft()
    assert write(checkout, draft, scope=granted(draft)) == ()
    assert load_bindings(checkout).entries == ()
    (checkout / "input").mkdir()
    (checkout / IMAGES["Composition"]).write_bytes(b"composition pixels")
    bindings = Bindings(
        entries=(
            Binding(slot="Composition", image=IMAGES["Composition"], purpose="the scene to keep"),
            Binding(slot="Palette", image=IMAGES["Palette"], purpose="the colours to borrow"),
        )
    )

    assert write(checkout, draft, scope=granted(draft), bindings=bindings) == ()

    assert load_bindings(checkout) == bindings
    assert read_template(checkout) == draft.graph
    assert sorted(path.name for path in (checkout / "input").iterdir()) == ["composition.png"]
    assert (checkout / IMAGES["Composition"]).read_bytes() == b"composition pixels"
    commit_all(checkout)
    inspection = inspect_version(checkout, image_catalog())
    # Composition has a committed file; Palette's file is absent; Texture has no binding.
    assert sorted(b.slot or "" for b in inspection.blockers if b.kind == "missing_image") == [
        "Palette",
        "Texture",
    ]
    assert sorted(inspection.inputs) == ["Composition"]


_VALID = Binding(slot="Palette", image=IMAGES["Palette"], purpose="the colours to borrow")


@pytest.mark.parametrize(
    ("entry", "needle"),
    [
        pytest.param(_VALID, None, id="control-accepted"),
        pytest.param(_VALID.model_copy(update={"slot": "Sky"}), "Sky", id="unknown-role"),
        pytest.param(
            _VALID.model_copy(update={"image": "/etc/palette.png"}), "input/", id="absolute-path"
        ),
        pytest.param(
            _VALID.model_copy(update={"image": "input/../x.png"}), "input/", id="escapes-input"
        ),
        pytest.param(
            _VALID.model_copy(update={"image": "palette.png"}), "input/", id="outside-input"
        ),
        pytest.param(_VALID.model_copy(update={"purpose": ""}), "purpose", id="no-purpose"),
    ],
)
def test_a_binding_that_breaks_the_path_or_role_rules_writes_nothing(
    tmp_path: Path, entry: Binding, needle: str | None
) -> None:
    checkout = empty_checkout(tmp_path)
    draft = three_input_draft()
    before = snapshot(checkout)

    objections = write(
        checkout, draft, scope=granted(draft), bindings=Bindings(entries=(entry,))
    )

    if needle is None:
        assert objections == ()
        return
    assert mentions(objections, needle)
    assert snapshot(checkout) == before


def test_a_slot_bound_twice_writes_nothing(tmp_path: Path) -> None:
    checkout = empty_checkout(tmp_path)
    draft = three_input_draft()
    twice = Bindings(entries=(_VALID, _VALID.model_copy(update={"purpose": "again"})))
    before = snapshot(checkout)

    objections = write(checkout, draft, scope=granted(draft), bindings=twice)

    assert mentions(objections, "Palette")
    assert snapshot(checkout) == before


def _draft_with_unknown_type() -> Draft:
    catalog = image_catalog(without=("LayerFilter: AddGrain",))
    return construct(
        Choices(ROLES, (MATCH_OP, BLEND_OP, GRAIN_OP, RESULT_OP)), catalog
    )


def _draft_with_unresolved_choice() -> Draft:
    unchosen = Operation("Blend", "ImageBlend", connections=BLEND_OP.connections)
    return three_input_draft(operations=(MATCH_OP, unchosen, GRAIN_OP, RESULT_OP))


def _draft_without_output() -> Draft:
    return three_input_draft(operations=(MATCH_OP, BLEND_OP, GRAIN_OP))


def _draft_with_a_cycle() -> Draft:
    looped = Operation("Grain", "LayerFilter: AddGrain", connections={"image": "Result"})
    return three_input_draft(operations=(MATCH_OP, BLEND_OP, looped, RESULT_OP))


@pytest.mark.parametrize(
    ("make", "needle"),
    [
        pytest.param(three_input_draft, None, id="control-complete"),
        pytest.param(_draft_with_unknown_type, "AddGrain", id="unknown-node-type"),
        pytest.param(_draft_with_unresolved_choice, "blend_mode", id="unresolved-choice"),
        pytest.param(_draft_without_output, "output", id="no-output"),
        pytest.param(_draft_with_a_cycle, "Grain", id="cycle"),
    ],
)
def test_a_draft_with_an_objection_or_an_unresolved_choice_is_not_written(
    tmp_path: Path, make: Any, needle: str | None
) -> None:
    checkout = empty_checkout(tmp_path)
    draft = make()
    before = snapshot(checkout)

    objections = write(checkout, draft, scope=granted(draft))

    if needle is None:
        assert objections == ()
        return
    assert mentions(objections, needle)
    assert snapshot(checkout) == before


def test_renaming_a_role_outside_the_grant_changes_no_slot_or_binding(tmp_path: Path) -> None:
    checkout = empty_checkout(tmp_path)
    stored = three_input_draft()
    bindings = Bindings(
        entries=tuple(
            Binding(slot=role, image=IMAGES[role], purpose=f"the {role} image") for role in ROLES
        )
    )
    assert write(checkout, stored, scope=granted(stored), bindings=bindings) == ()
    renamed = construct(
        Choices(
            roles=("Scene", "Palette", "Texture"),
            operations=(
                replace(
                    MATCH_OP,
                    connections={**MATCH_OP.connections, "image_target": "Scene"},
                ),
                BLEND_OP,
                GRAIN_OP,
                RESULT_OP,
            ),
        ),
        image_catalog(),
    )
    assert renamed.graph == stored.graph and renamed.slots != stored.slots
    before = snapshot(checkout)

    objections = write(checkout, renamed, scope={renamed.node_id("Grain")})

    assert mentions(objections, "Composition")
    assert snapshot(checkout) == before
    assert load_bindings(checkout) == bindings
    assert read_declarations(checkout).slots == stored.slots


def test_a_draft_node_outside_the_grant_is_not_written(tmp_path: Path) -> None:
    checkout = empty_checkout(tmp_path)
    draft = three_input_draft()
    before = snapshot(checkout)
    withheld = draft.node_id("Grain")

    objections = write(checkout, draft, scope=granted(draft) - {withheld})

    assert mentions(objections, withheld)
    assert snapshot(checkout) == before


SCOPE = {TEXTURE, BLEND, GRAIN, SAVE, TINT}
TINT_VALUES = {"cyan_red": 0.1, "magenta_green": 0, "yellow_blue": 0}


def reviewed(base: Path, edit: Edit) -> Restructured:
    """The in-memory result of `edit` on `base`'s effective version, as the editor reviews it."""
    declared = read_declarations(base)
    return restructure(
        assemble_target(base),
        edit,
        slots=declared.slots,
        bindings=load_bindings(base),
        catalog=CATALOG,
        scope=SCOPE,
        pins=declared.pins,
        frozen=frozen_inputs(base),
    )


TINT_EDIT = Edit(
    insertions=(
        Insertion(TINT, "LayerColor: ColorBalance", on=(SAVE, "images"), input="image",
                  values=TINT_VALUES),
    ),
    removals=(Removal("Texture", bypass={BLEND: "image1"}),),
)


def reviewed_adaptation(base: Path) -> Restructured:
    """The tint of a source version brought onto `base` instead of inserted."""
    source = assemble_target(base)
    source["300"] = {
        "class_type": "LayerColor: ColorBalance",
        "inputs": {"image": [GRAIN, 0], **TINT_VALUES},
    }
    selection = Selection(
        nodes={"300": TINT},
        feeds={("300", "image"): (GRAIN, 0)},
        result=("300", 0),
        on=(SAVE, "images"),
    )
    declared = read_declarations(base)
    return adapt(
        source,
        selection,
        assemble_target(base),
        slots=declared.slots,
        bindings=load_bindings(base),
        catalog=CATALOG,
        scope=SCOPE,
        pins=declared.pins,
        frozen=frozen_inputs(base),
    )


def test_removing_a_role_drops_its_declaration_binding_and_values_and_keeps_the_rest(
    tmp_path: Path,
) -> None:
    base = stored_version(tmp_path / "base")
    before_template = read_template(base)
    before_graph = assemble_target(base)
    before_files = snapshot(base)
    before_pins = read_declarations(base).pins
    assert before_pins  # the pin on the match method is what the write must keep
    result = reviewed(base, TINT_EDIT)
    assert result.objections == ()

    assert write(base, result, scope=SCOPE) == ()

    assert assemble_target(base) == result.graph
    assert graph_difference(before_graph, assemble_target(base)) == result.difference
    template = read_template(base)
    for kept in (COMPOSITION, PALETTE, MATCH):
        assert template[kept] == before_template[kept]  # a pin or override is not the template's
    # The bypass rewires Grain's image from the removed Blend to Blend's own first input, the
    # Match output. Only that connection changes; the template's other values are kept.
    rewired = {**before_template[GRAIN]["inputs"], "image": [MATCH, 0]}
    assert template[GRAIN] == {**before_template[GRAIN], "inputs": rewired}
    assert TEXTURE not in template and BLEND not in template and TINT in template
    declared = read_declarations(base)
    assert [slot.name for slot in declared.slots] == ["Composition", "Palette"]
    assert declared.pins == before_pins
    assert [entry.slot for entry in load_bindings(base).entries] == ["Composition", "Palette"]
    named = {node for values in surface_files(base).values() for node in values}
    assert {TEXTURE, BLEND}.isdisjoint(named)
    assert surface_files(base)["zz-tuning.yaml"][GRAIN] == {"grain_power": 0.37}
    after_files = snapshot(base)
    for kept in ("goal.yaml", "clo/policy.yaml", *IMAGES.values()):
        assert after_files[kept] == before_files[kept]  # the image of the removed role stays too


@pytest.mark.parametrize("how", ["inserted", "adapted"])
def test_an_added_effect_is_editable_through_the_scalar_edit_surface(
    tmp_path: Path, how: str
) -> None:
    base = stored_version(tmp_path / "base")
    result = reviewed(base, TINT_EDIT) if how == "inserted" else reviewed_adaptation(base)
    assert result.objections == ()
    assert write(base, result, scope=SCOPE) == ()
    commit_all(base)

    objections = write_change(
        base, scope={TINT}, edits=[SetControl(node_id=TINT, key="cyan_red", value=0.3)]
    )

    assert objections == ()
    assert assemble_target(base)[TINT]["inputs"]["cyan_red"] == 0.3
    untouched = {k: v for k, v in assemble_target(base).items() if k != TINT}
    assert untouched == {k: v for k, v in result.graph.items() if k != TINT}


def _changed(result: Restructured, node: str, key: str, value: Any) -> Restructured:
    graph = {**result.graph, node: {**result.graph[node], "inputs": {
        **result.graph[node]["inputs"], key: value}}}
    return replace(result, graph=graph)


def _unreviewed(base: Path) -> Restructured:
    """A removal of a slot the version does not have, which the review itself objects to."""
    return reviewed(base, Edit(removals=(Removal("Sky"),)))


@pytest.mark.parametrize(
    ("change", "scope", "needle"),
    [
        pytest.param(lambda r, b: r, SCOPE, None, id="control-reviewed"),
        pytest.param(lambda r, b: r, SCOPE - {TINT}, TINT, id="outside-the-grant"),
        pytest.param(lambda r, b: _changed(r, MATCH, "method", "hm"), SCOPE | {MATCH}, "method",
                     id="pinned-input"),
        pytest.param(lambda r, b: _changed(r, GRAIN, "grain_scale", 2), SCOPE, "grain_scale",
                     id="frozen-input"),
        pytest.param(lambda r, b: _changed(r, COMPOSITION, "image", "input/other.png"),
                     SCOPE | {COMPOSITION}, "image", id="bound-image"),
        pytest.param(lambda r, b: _unreviewed(b), SCOPE, "Sky", id="objected-review"),
    ],
)
def test_a_version_that_breaks_a_protection_or_the_grant_is_not_written(
    tmp_path: Path, change: Any, scope: set[str], needle: str | None
) -> None:
    base = stored_version(tmp_path / "base")
    result = change(reviewed(base, TINT_EDIT), base)
    before = snapshot(base)

    objections = write(base, result, scope=scope)

    if needle is None:
        assert objections == ()
        return
    assert mentions(objections, needle)
    assert snapshot(base) == before


def test_slots_declared_in_the_scoring_goal_are_never_moved_or_duplicated(tmp_path: Path) -> None:
    base = stored_version(tmp_path / "base", slots_in_goal=True)
    result = reviewed(base, TINT_EDIT)
    assert result.objections == ()
    before = snapshot(base)

    objections = write(base, result, scope=SCOPE)

    assert mentions(objections, "goal.yaml")
    assert snapshot(base) == before
