"""Preparing a detached candidate whose bound reference images live in the original project.

The engine edits a detached checkout of the project, which holds only what Git does. A bound image
that was never added to Git is in the original project alone, so preparation reads it from there,
under the binding and workflow version of the candidate's own base. Whoever made the edit, a
literal change written offline or an SDK's file edit, the checkout prepares to the same candidate,
and what was reviewed is what a submission would upload.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection
from pathlib import Path
from typing import Any

import pytest

from comfy_opt import proposal_check
from comfy_opt.change import Blocker, RetainedImage, SetControl
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.directed_run import Approval, Refusal, approve
from tests.support.checks import add_image_loader, declare_slots, place_image, write_bindings
from tests.support.detached import detached, prepare, present, write_literal
from tests.support.directed import (
    recorded_target,
    source_with_image_loader,
    use_available_checkpoint,
)
from tests.support.execution import REFERENCE_BYTES, SCOPE, TINT, Driver, Ids
from tests.support.proposals import commit_parent, mentions, set_surface
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

IMAGE = "input/refs/subject.png"
"""A project-relative path below the top of `input/`."""
DIGEST = hashlib.sha256(REFERENCE_BYTES).hexdigest()
REVIEWED = {"subject": DIGEST}
CFG_7 = SetControl(node_id="3", key="cfg", value=7)
IDS = Ids()


def project_with(
    tmp_path: Path,
    *,
    tracked: bool = False,
    ignored: bool = False,
    available: bool = True,
    texture: bool = False,
) -> Path:
    """The recorded text-to-image project with image loader "10" bound to `IMAGE` as slot
    "subject". The image is in Git when `tracked`; otherwise it was never added: untracked, or
    ignored when `ignored`. `texture` also declares an unbound slot on loader "11"."""
    target = recorded_target(tmp_path)
    if available:
        use_available_checkpoint(target)
    add_image_loader(target, "10")
    slots = [("subject", "10")]
    if texture:
        add_image_loader(target, "11")
        slots.append(("texture", "11"))
    declare_slots(target, *slots)
    write_bindings(target, ("subject", IMAGE, "the subject to match"))
    if ignored:
        (target / ".gitignore").write_text("input/\n")
    if tracked:
        place_image(target, IMAGE)
    commit_parent(target)
    if not tracked:
        place_image(target, IMAGE)
        assert git(target, "ls-files", "--", IMAGE) == ""  # it was never in Git
    return target


def untouched(project: Path) -> tuple[str, bytes | None, int | None]:
    """The project's Git state, and the bound image's bytes and modification time."""
    path = project / IMAGE
    stat = path.stat().st_mtime_ns if path.is_file() else None
    return git(project, "status", "--porcelain"), path.read_bytes() if stat else None, stat


# Reading the image the checkout lacks


@pytest.mark.parametrize("ignored", [False, True], ids=["untracked", "ignored"])
def test_an_image_that_was_never_in_git_is_read_from_the_original_project_as_bound(
    tmp_path: Path, ignored: bool
) -> None:
    project = project_with(tmp_path, ignored=ignored)
    before = untouched(project)

    with detached(project) as checkout:
        assert not (checkout / IMAGE).exists()
        prepared = prepare(
            checkout, source_with_image_loader(), project, scope=("3",), inputs=REVIEWED
        )

        assert prepared.candidate.objections == () and prepared.candidate.blockers == ()
        (reference,) = prepared.references
        assert (reference.slot, reference.node_id, reference.image) == ("subject", "10", IMAGE)
        assert reference.content == REFERENCE_BYTES
        assert not (checkout / IMAGE).exists()  # nothing was copied in

    assert untouched(project) == before


def test_without_an_original_project_the_missing_image_still_blocks_as_before(
    tmp_path: Path,
) -> None:
    project = project_with(tmp_path)

    with detached(project) as checkout:
        prepared = prepare(checkout, source_with_image_loader(), None, scope=("3",))

    assert prepared.candidate.blockers == (
        Blocker(kind="missing_image", node_id="10", slot="subject"),
    )
    assert prepared.references == ()


@pytest.mark.parametrize("how", ["absent", "directory", "outside_input"])
def test_an_image_the_original_project_cannot_supply_is_a_blocker_naming_its_slot(
    tmp_path: Path, how: str
) -> None:
    project = project_with(tmp_path)
    path = project / IMAGE
    path.unlink()
    if how == "directory":
        path.mkdir()
    elif how == "outside_input":
        elsewhere = tmp_path / "elsewhere.png"
        elsewhere.write_bytes(REFERENCE_BYTES)
        path.symlink_to(elsewhere)

    with detached(project) as checkout:
        candidate = prepare(
            checkout, source_with_image_loader(), project, scope=("3",)
        ).candidate

    assert candidate.blockers == (Blocker(kind="missing_image", node_id="10", slot="subject"),)
    assert not candidate.ready


# Identity: what was reviewed is what is used


@pytest.mark.parametrize(
    ("reviewed", "replaced", "stale"),
    [
        pytest.param(REVIEWED, False, False, id="as_reviewed"),
        pytest.param(REVIEWED, True, True, id="changed_since_review"),
        pytest.param(None, True, False, id="no_identity_known"),
    ],
)
def test_an_image_changed_in_the_original_since_it_was_reviewed_is_stale(
    tmp_path: Path, reviewed: dict[str, str] | None, replaced: bool, stale: bool
) -> None:
    project = project_with(tmp_path)
    if replaced:
        (project / IMAGE).write_bytes(b"replaced after review")

    with detached(project) as checkout:
        found = prepare(
            checkout, source_with_image_loader(), project, scope=("3",), inputs=reviewed
        ).candidate.objections

    if stale:
        (message,) = mentions(found, "subject", "stale")
        assert "replaced after review" not in message
    else:
        assert found == ()


def test_the_binding_and_the_version_are_the_candidates_even_when_the_original_is_newer(
    tmp_path: Path,
) -> None:
    project = project_with(tmp_path, ignored=True)
    base = git(project, "rev-parse", "HEAD")
    (project / "input" / "refs" / "other.png").write_bytes(b"\x89PNG a different subject")
    write_bindings(project, ("subject", "input/refs/other.png", "a different subject"))
    set_surface(project, "sampler.yaml", "3", cfg=6)
    commit_parent(project)
    assert git(project, "rev-parse", "HEAD") != base

    with detached(project, start=base) as checkout:
        prepared = prepare(
            checkout, source_with_image_loader(), project, scope=("3",), inputs=REVIEWED, base=base
        )

    assert prepared.candidate.base == base
    assert prepared.candidate.objections == () and prepared.candidate.blockers == ()
    assert prepared.candidate.difference.controls == ()  # the base's cfg 8, not the newer 6
    (reference,) = prepared.references
    assert (reference.image, reference.content) == (IMAGE, REFERENCE_BYTES)


@pytest.mark.parametrize("candidate_keeps_it", [True, False], ids=["intact", "deleted"])
def test_a_committed_image_is_never_replaced_by_a_newer_copy_in_the_original(
    tmp_path: Path, candidate_keeps_it: bool
) -> None:
    project = project_with(tmp_path, tracked=True)
    (project / IMAGE).write_bytes(b"edited later in the original")

    with detached(project) as checkout:
        if not candidate_keeps_it:
            (checkout / IMAGE).unlink()
        prepared = prepare(checkout, source_with_image_loader(), project, scope=("3",))

    if candidate_keeps_it:
        (reference,) = prepared.references
        assert reference.content == REFERENCE_BYTES  # the committed bytes
        assert prepared.candidate.blockers == ()
    else:
        assert prepared.candidate.blockers == (
            Blocker(kind="missing_image", node_id="10", slot="subject"),
        )
        assert prepared.references == ()


# One preparation, whoever made the edit


def test_a_literal_edit_and_an_equivalent_file_edit_prepare_to_the_same_candidate(
    tmp_path: Path,
) -> None:
    project = project_with(tmp_path, available=False, texture=True)
    asked: dict[str, Any] = {"scope": ("3",), "inputs": REVIEWED}
    literal_source, file_source = source_with_image_loader(), source_with_image_loader()

    with detached(project) as by_literal, detached(project) as by_file:
        assert write_literal(by_literal, scope=("3",), edits=[CFG_7]) == ()
        set_surface(by_file, "sampler.yaml", "3", cfg=7)  # the same change, as an SDK writes it
        literal = prepare(by_literal, literal_source, project, **asked)
        edited = prepare(by_file, file_source, project, **asked)

    changes = literal.candidate.difference.controls
    assert [(c.node_id, c.key, c.before, c.after) for c in changes] == [("3", "cfg", 8, 7)]
    assert {b.kind for b in literal.candidate.blockers} == {"missing_resource", "missing_image"}
    assert [r.slot for r in literal.references] == ["subject"]  # an input fact, from the original
    assert literal == edited  # candidate, effective settings, catalog, pins and input facts
    assert len(literal_source.requested) == len(file_source.requested) == 1


def test_an_unchanged_detached_candidate_has_no_change_and_asks_the_catalog_once(
    tmp_path: Path,
) -> None:
    project = project_with(tmp_path)
    source = source_with_image_loader()

    with detached(project) as checkout:
        candidate = prepare(checkout, source, project, scope=(), inputs=REVIEWED).candidate

    difference = candidate.difference
    assert difference.nodes == () and difference.controls == () and difference.links == ()
    assert difference.preserved_links
    assert candidate.ready
    assert len(source.requested) == 1


# What is approved is what is uploaded


def reviewed_driver(tmp_path: Path) -> Driver:
    """A tint project whose bound image was never added to Git."""
    return Driver(tmp_path, tracked=False)


def terms(driver: Driver, **changes: Any) -> dict[str, Any]:
    known = {"subject": DIGEST}
    return {**IDS.kwargs(), **driver.request(), "inputs": known, **changes}


def approved(driver: Driver, checkout: Path) -> Approval:
    """Write the tint offline, prepare the written checkout and grant what was reviewed."""
    assert write_literal(checkout, scope=SCOPE, edits=[TINT]) == ()
    wanted = terms(driver)
    candidate = prepare(
        checkout, driver.service, driver.target, scope=SCOPE, inputs=wanted["inputs"]
    ).candidate
    assert candidate.ready, (candidate.objections, candidate.blockers)
    return approve(candidate, **wanted)


def test_the_reviewed_bytes_of_the_original_image_are_what_materialization_uploads(
    tmp_path: Path,
) -> None:
    driver = reviewed_driver(tmp_path)
    source_file = driver.target / "input" / "ref.png"
    before = source_file.stat().st_mtime_ns

    with detached(driver.target) as checkout:
        approval = approved(driver, checkout)
        made = present(checkout, driver.service, approval, driver.target, **terms(driver))

        assert not (checkout / "input" / "ref.png").exists()

    (upload,) = made.uploads
    assert (upload.slot, upload.node_id, upload.name) == ("subject", "11", "ref.png")
    assert upload.content == REFERENCE_BYTES and upload.sha256 == DIGEST
    assert made.graph["20"]["inputs"]["strength"] == 0.15
    assert [(c.node_id, c.key) for c in made.difference.controls] == [("20", "strength")]
    assert source_file.read_bytes() == REFERENCE_BYTES
    assert source_file.stat().st_mtime_ns == before
    assert driver.service.enqueue_calls == 0 and driver.service.uploads == []


@pytest.mark.parametrize("change", ["replaced", "removed"])
def test_an_image_changed_in_the_original_after_approval_materializes_nothing(
    tmp_path: Path, change: str
) -> None:
    driver = reviewed_driver(tmp_path)
    source_file = driver.target / "input" / "ref.png"

    with detached(driver.target) as checkout:
        approval = approved(driver, checkout)
        if change == "replaced":
            source_file.write_bytes(b"\x89PNG another image")
        else:
            source_file.unlink()

        with pytest.raises(Refusal) as raised:
            present(checkout, driver.service, approval, driver.target, **terms(driver))

    assert mentions(raised.value.objections, "subject")
    assert driver.service.enqueue_calls == 0 and driver.service.uploads == []


def test_an_image_changed_in_the_original_during_discovery_is_uploaded_as_approved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    driver = reviewed_driver(tmp_path)
    discover = driver.service.node_catalog

    def interfered(class_types: Collection[str]) -> NodeCatalog:
        (driver.target / "input" / "ref.png").write_bytes(b"\x89PNG another image")
        return discover(class_types)

    with detached(driver.target) as checkout:
        approval = approved(driver, checkout)
        asked_terms = terms(driver)  # gathered first, so no other discovery meets the change
        monkeypatch.setattr(driver.service, "node_catalog", interfered)
        made = present(checkout, driver.service, approval, driver.target, **asked_terms)

    (upload,) = made.uploads
    assert upload.content == REFERENCE_BYTES and upload.sha256 == DIGEST


# A retained copy of the selected version's image

KEPT = "input/kept/subject-v1.png"
"""Where a copy of the image was retained: not the bound path."""
RETAINED = {"subject": RetainedImage(KEPT, DIGEST)}


def retain(project: Path, content: bytes = REFERENCE_BYTES) -> None:
    """Keep a copy at `KEPT`, and let the bound image's current file become another picture."""
    (project / KEPT).parent.mkdir(parents=True, exist_ok=True)
    (project / KEPT).write_bytes(content)
    (project / IMAGE).write_bytes(b"\x89PNG the current picture")


@pytest.mark.parametrize("tracked", [False, True], ids=["never_in_git", "in_git"])
def test_a_selected_retained_copy_supplies_the_image_whatever_the_current_file_holds(
    tmp_path: Path, tracked: bool
) -> None:
    project = project_with(tmp_path, tracked=tracked, ignored=not tracked)
    retain(project)
    before = untouched(project)

    with detached(project) as checkout:
        prepared = prepare(
            checkout,
            source_with_image_loader(),
            project,
            scope=("3",),
            inputs=REVIEWED,
            retained=RETAINED,
        )

    assert prepared.candidate.objections == () and prepared.candidate.blockers == ()
    (reference,) = prepared.references
    assert (reference.slot, reference.image) == ("subject", IMAGE)  # as bound, so uploaded as such
    assert reference.source == KEPT  # never the current file's path
    assert reference.content == REFERENCE_BYTES
    assert untouched(project) == before


@pytest.mark.parametrize("how", ["absent", "changed", "directory", "outside_input", "no_project"])
def test_a_missing_or_changed_retained_copy_blocks_and_the_current_file_never_replaces_it(
    tmp_path: Path, how: str
) -> None:
    project = project_with(tmp_path, ignored=True)
    retain(project)
    (project / IMAGE).write_bytes(REFERENCE_BYTES)  # the bound path now holds the reviewed bytes
    kept = project / KEPT
    if how == "absent":
        kept.unlink()
    elif how == "changed":
        kept.write_bytes(b"\x89PNG altered after review")
    elif how in ("directory", "outside_input"):
        kept.unlink()
        if how == "directory":
            kept.mkdir()
        else:
            (tmp_path / "elsewhere.png").write_bytes(REFERENCE_BYTES)
            kept.symlink_to(tmp_path / "elsewhere.png")

    with detached(project) as checkout:
        prepared = prepare(
            checkout,
            source_with_image_loader(),
            None if how == "no_project" else project,
            scope=("3",),
            retained=RETAINED,
        )

    assert prepared.candidate.blockers == (
        Blocker(kind="missing_image", node_id="10", slot="subject"),
    )
    assert prepared.references == ()


def test_materialization_uploads_the_retained_bytes_and_refuses_a_copy_changed_after_approval(
    tmp_path: Path,
) -> None:
    driver = reviewed_driver(tmp_path)
    kept = driver.target / "input" / "kept" / "ref-v1.png"
    kept.parent.mkdir()
    kept.write_bytes(REFERENCE_BYTES)
    (driver.target / "input" / "ref.png").write_bytes(b"\x89PNG the current picture")
    retained = {"subject": RetainedImage("input/kept/ref-v1.png", DIGEST)}
    wanted = terms(driver)

    with detached(driver.target) as checkout:
        assert write_literal(checkout, scope=SCOPE, edits=[TINT]) == ()
        candidate = prepare(
            checkout,
            driver.service,
            driver.target,
            scope=SCOPE,
            inputs=wanted["inputs"],
            retained=retained,
        ).candidate
        approval = approve(candidate, **wanted)
        made = present(
            checkout, driver.service, approval, driver.target, retained=retained, **wanted
        )
        kept.write_bytes(b"\x89PNG altered after approval")
        with pytest.raises(Refusal) as raised:
            present(
                checkout, driver.service, approval, driver.target, retained=retained, **wanted
            )

    (upload,) = made.uploads
    assert (upload.slot, upload.name, upload.content) == ("subject", "ref.png", REFERENCE_BYTES)
    assert mentions(raised.value.objections, "subject")
    assert driver.service.enqueue_calls == 0 and driver.service.uploads == []


def test_a_committed_image_that_git_cannot_read_is_never_replaced_by_the_original_s_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = project_with(tmp_path, tracked=True)
    (project / IMAGE).write_bytes(b"edited later in the original")
    real = proposal_check._git

    def failing(worktree: Path, *arguments: str) -> bytes:
        if any(IMAGE in argument for argument in arguments):
            raise ComfyOptError("git_failed", f"git {arguments[0]} failed")
        return real(worktree, *arguments)

    with detached(project) as checkout:
        (checkout / IMAGE).unlink()
        monkeypatch.setattr(proposal_check, "_git", failing)
        prepared = prepare(checkout, source_with_image_loader(), project, scope=("3",))

    assert prepared.candidate.blockers == (
        Blocker(kind="missing_image", node_id="10", slot="subject"),
    )
    assert prepared.references == ()
