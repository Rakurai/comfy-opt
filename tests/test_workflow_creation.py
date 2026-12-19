"""R5f and R5g: a JSON creation request builds the first workflow offline in a started project.

The request is plain data (`tests/support/creation.py`): roles, operations, the recorded node
catalog for them and optionally bindings. The written checkout is read back only through the
ordinary readers (assembled graph, declarations, bindings, `inspect_version`) after a commit, as a
reviewer or the driver would see it. The writer's own protections (grant, pins, bindings rules) are
covered in `tests/test_workflow_files.py`; here a refusal is judged by what it leaves in the
checkout and what it reports.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import inspect_version
from comfy_opt.core.assembler import assemble_target
from comfy_opt.core.bindings import Binding, load_bindings
from comfy_opt.core.workflow_inputs import read_declarations
from tests.support.adapter import make_adapter
from tests.support.construction import image_catalog, links, upstream
from tests.support.creation import (
    GRAIN_POWER,
    IMAGES,
    PIXELS,
    PURPOSES,
    ROLES,
    changed_paths,
    create,
    permitted_by,
    request,
    started_project,
)
from tests.support.proposals import mentions
from tests.support.targets import commit_all
from tests.support.workflow_files import snapshot, stored_version

pytestmark = pytest.mark.usefixtures("isolated_git")

IMAGE_FILES = {IMAGES[role]: PIXELS[role] for role in ROLES}


def only(graph: dict[str, Any], class_type: str) -> str:
    (found,) = (i for i, node in graph.items() if node["class_type"] == class_type)
    return found


def test_the_choices_become_three_independent_roles_adjustable_grain_and_a_graph(
    tmp_path: Path,
) -> None:
    project = started_project(tmp_path / "project")

    assert create(project, request()) == ()

    commit_all(project)
    graph = assemble_target(project)
    declared = read_declarations(project)
    assert [slot.name for slot in declared.slots] == list(ROLES)
    loader = {slot.name: slot.node_id for slot in declared.slots}
    assert len(set(loader.values())) == 3
    assert all(graph[node_id]["class_type"] == "LoadImage" for node_id in loader.values())
    match, blend = only(graph, "ColorMatch"), only(graph, "ImageBlend")
    grain, save = only(graph, "LayerFilter: AddGrain"), only(graph, "SaveImage")
    assert {name: src for name, src, _ in links(graph[match])} == {
        "image_ref": loader["Palette"],
        "image_target": loader["Composition"],
    }
    assert {name: src for name, src, _ in links(graph[blend])} == {
        "image1": match,
        "image2": loader["Texture"],
    }
    assert {name: src for name, src, _ in links(graph[grain])} == {"image": blend}
    assert {name: src for name, src, _ in links(graph[save])} == {"images": grain}
    assert upstream(graph, save) == {match, blend, grain, *loader.values()}

    inspection = inspect_version(project, image_catalog())
    assert inspection.outputs == (save,)
    power = inspection.node(grain).control("grain_power")
    assert power.value == GRAIN_POWER and not power.frozen and not power.pinned
    assert inspection.node(grain).control("grain_scale").value == 1  # the catalog default
    unbound = {b.slot for b in inspection.blockers if b.kind == "missing_image"}
    assert unbound == set(ROLES)
    assert load_bindings(project).entries == ()


def test_the_same_choices_with_bindings_point_each_role_at_its_project_image(
    tmp_path: Path,
) -> None:
    unbound = started_project(tmp_path / "unbound")
    assert create(unbound, request()) == ()
    project = started_project(tmp_path / "project", files=IMAGE_FILES)

    assert create(project, request(bound=True)) == ()

    commit_all(project)
    assert assemble_target(project) == assemble_target(unbound)
    assert load_bindings(project).entries == tuple(
        Binding(slot=role, image=IMAGES[role], purpose=PURPOSES[role]) for role in ROLES
    )
    inspection = inspect_version(project, image_catalog())
    assert [b for b in inspection.blockers if b.kind == "missing_image"] == []
    assert dict(inspection.inputs) == {
        role: hashlib.sha256(PIXELS[role]).hexdigest() for role in ROLES
    }
    assert dict(inspection.purposes) == PURPOSES
    assert {name: (project / name).read_bytes() for name in IMAGE_FILES} == IMAGE_FILES


def test_a_creation_changes_only_paths_the_started_project_permits(tmp_path: Path) -> None:
    adapter = make_adapter()
    manifest = adapter.bootstrap("project")
    project = started_project(tmp_path / "project", manifest, IMAGE_FILES)

    assert create(project, request(bound=True)) == ()

    changed = changed_paths(project)
    assert "template.json" in changed
    beyond = {path for path in changed if not permitted_by(path, manifest.surface)}
    assert beyond == set(adapter.structural_paths())


def _binding(**changes: str) -> Callable[[dict[str, Any]], None]:
    def mutate(document: dict[str, Any]) -> None:
        document["bindings"][1].update(changes)

    return mutate


def _operation(index: int, part: str, **changes: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(document: dict[str, Any]) -> None:
        document["operations"][index][part].update(changes)

    return mutate


REFUSED: list[tuple[str, Callable[[dict[str, Any]], None], str | None]] = [
    ("grants-targets", lambda r: r.update(grant=["1"]), "grant"),
    ("adds-editable-paths", lambda r: r.update(allowed_paths=["clo/policy.yaml"]), "allowed_paths"),
    ("asks-to-execute", lambda r: r.update(run=True), "run"),
    ("operation-grants", lambda r: r["operations"][0].update(scope=["1"]), "scope"),
    ("no-roles", lambda r: r.pop("roles"), "roles"),
    ("roles-not-a-list", lambda r: r.update(roles="Composition"), "roles"),
    ("repeated-role", lambda r: r["roles"].append("Palette"), None),
    ("no-operations", lambda r: r.pop("operations"), "operations"),
    ("operation-without-type", lambda r: r["operations"][0].pop("class_type"), "class_type"),
    ("no-catalog", lambda r: r.pop("catalog"), "catalog"),
    ("catalog-without-loader", lambda r: r["catalog"]["nodes"].pop("LoadImage"), None),
    ("unknown-node-type", lambda r: r["catalog"]["nodes"].pop("LayerFilter: AddGrain"), "AddGrain"),
    ("unknown-connection", _operation(1, "connections", image2="Tint"), "Tint"),
    ("unresolved-input", lambda r: r["operations"][1]["values"].pop("blend_mode"), "blend_mode"),
    ("value-outside-catalog", _operation(2, "values", grain_power=3), "grain_power"),
    ("binding-for-unknown-role", _binding(slot="Sky"), "Sky"),
    ("binding-outside-input", _binding(image="palette.png"), "input/"),
    ("bindings-not-a-list", lambda r: r.update(bindings="all"), "bindings"),
]


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [pytest.param(mutate, needle, id=name) for name, mutate, needle in REFUSED],
)
def test_a_malformed_request_or_unresolved_choice_is_reported_and_writes_nothing(
    tmp_path: Path, mutate: Callable[[dict[str, Any]], None], needle: str | None
) -> None:
    project = started_project(tmp_path / "project", files=IMAGE_FILES)
    document = request(bound=True)
    mutate(document)
    before = snapshot(project)

    objections = create(project, document)

    assert objections
    if needle is not None:
        assert mentions(objections, needle)
    assert snapshot(project) == before
    assert changed_paths(project) == set()


def test_a_workflow_already_present_is_not_replaced(tmp_path: Path) -> None:
    stored = stored_version(tmp_path / "stored")
    created = started_project(tmp_path / "created")
    assert create(created, request()) == ()
    commit_all(created)
    different = request()
    different["operations"][2]["values"]["grain_power"] = 0.9

    for checkout, document in ((stored, request()), (created, different)):
        before = snapshot(checkout)

        objections = create(checkout, document)

        assert objections
        assert snapshot(checkout) == before
