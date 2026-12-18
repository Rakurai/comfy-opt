"""Inspecting an accepted version of the recorded text-to-image workflow, before any render.

Expected facts come from the recorded catalog and the fixture graph, written out by hand. A
blocker is a fact about the version, never a failure: inspection returns in every case below.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.change import inspect_version
from comfy_opt.core.errors import ComfyOptError
from tests.support.directed import (
    recorded_target,
    source_with_image_loader,
    two_image_slots_one_bound,
    use_available_checkpoint,
)
from tests.support.fakes import UnreachableSource
from tests.support.proposals import commit_parent, freeze, set_surface
from tests.support.recorded import CHECKPOINT_CHOICES, SEED_MAXIMUM, recorded_source
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return recorded_target(tmp_path)


def test_a_node_shows_its_typed_connections_and_its_controls_with_their_facts(
    target: Path,
) -> None:
    inspection = inspect_version(target, recorded_source())

    assert inspection.revision == git(target, "rev-parse", "HEAD")
    decoder = inspection.node("8")
    assert decoder.class_type == "VAEDecode"
    assert [(k.name, k.source_node, k.source_slot, k.type) for k in decoder.links] == [
        ("samples", "3", 0, "LATENT"),
        ("vae", "4", 2, "VAE"),
    ]
    steps = inspection.node("3").control("steps")
    assert (steps.value, steps.default, steps.minimum, steps.maximum) == (20, 20, 1, 10000)
    assert inspection.node("3").control("seed").seed is True
    assert inspection.node("3").control("cfg").seed is False
    assert inspection.outputs == ("9",)


def test_the_recorded_seed_maximum_survives_the_catalog_and_inspection_exactly(
    target: Path,
) -> None:
    seed = inspect_version(target, recorded_source()).node("3").control("seed")

    assert seed.maximum == SEED_MAXIMUM
    assert isinstance(seed.maximum, int)  # a float field would give 18446744073709551616


def test_an_unavailable_checkpoint_is_a_missing_resource_with_the_installed_alternatives(
    target: Path,
) -> None:
    inspection = inspect_version(target, recorded_source())

    (blocker,) = inspection.blockers
    assert (blocker.kind, blocker.node_id, blocker.key) == ("missing_resource", "4", "ckpt_name")
    assert blocker.alternatives == CHECKPOINT_CHOICES
    assert inspection.node("4").control("ckpt_name").value == "v1-5-pruned-emaonly.safetensors"


def test_an_available_checkpoint_leaves_no_blocker(target: Path) -> None:
    use_available_checkpoint(target)

    assert inspect_version(target, recorded_source()).blockers == ()


def test_a_draft_with_an_unbound_image_slot_is_inspectable_and_names_only_that_slot(
    target: Path,
) -> None:
    use_available_checkpoint(target)
    two_image_slots_one_bound(target)

    inspection = inspect_version(target, source_with_image_loader())

    (blocker,) = inspection.blockers
    assert (blocker.kind, blocker.slot, blocker.node_id) == ("missing_image", "texture", "11")
    assert set(inspection.inputs) == {"subject"}


def test_a_bound_image_missing_from_disk_is_a_missing_image_not_a_missing_resource(
    target: Path,
) -> None:
    use_available_checkpoint(target)
    two_image_slots_one_bound(target)
    (target / "input" / "ref.png").unlink()

    inspection = inspect_version(target, source_with_image_loader())

    assert {(b.kind, b.slot) for b in inspection.blockers} == {
        ("missing_image", "subject"),
        ("missing_image", "texture"),
    }


def test_an_unreachable_catalog_is_a_discovery_failure_that_judges_no_resource(
    target: Path,
) -> None:
    inspection = inspect_version(target, UnreachableSource(ComfyOptError("comfy_unreachable", "x")))

    assert [b.kind for b in inspection.blockers] == ["discovery_failed"]
    assert inspection.node("3").control("steps").value == 20


def test_pins_freezes_and_effective_values_are_shown_independent_of_assessment_settings(
    target: Path,
) -> None:
    freeze(target, ("3", "cfg"))
    commit_parent(target)
    (target / "clo" / "policy.yaml").write_text(
        "platform_policy:\n  tuning:\n    frozen:\n      - {node_id: '3', key: cfg}\n"
    )

    inspection = inspect_version(target, recorded_source())

    assert inspection.node("3").control("cfg").frozen is True
    assert inspection.node("3").control("steps").frozen is False


def test_a_committed_version_ignores_uncommitted_edits_and_needs_no_goal(target: Path) -> None:
    (target / "goal.yaml").unlink()
    commit_parent(target)
    set_surface(target, "sampler.yaml", "3", steps=99)

    inspection = inspect_version(target, recorded_source())

    assert inspection.node("3").control("steps").value == 20
    assert inspection.inputs == {}
