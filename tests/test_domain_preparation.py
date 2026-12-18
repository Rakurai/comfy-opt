"""Preparing one workflow change for the installed engine, through the engine's own types.

The engine asks a platform to apply a literal request in a throwaway checkout of the chosen base
(`apply_request`) and then to prepare that checkout (`prepare`); a search and standalone
evaluation ask only for the second. These tests drive the engine's own `review` and
`PreparationContext`, and compare what comes back, so a literal request and the same edit made to
the files can only differ in who wrote the files. Each case reads the original project, never a
copy the platform made itself.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

import pytest
from clo.adapters.base_adapter import PlatformFailure
from clo.core.directed import review
from clo.core.domain import preparation_context
from clo.core.git_ops import detached_worktree
from clo.core.plugin_context import PluginContext
from clo.models.directed import DirectedReview
from clo.models.domain import Blocker, DomainPreparation, Work
from clo.models.manifest import Manifest

from comfy_opt.adapter import DirectedPreparation
from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from tests.support.catalogs import node_spec, widget
from tests.support.checks import (
    add_image_loader,
    add_node,
    declare_slots,
    place_image,
    write_bindings,
    write_workflow_inputs,
)
from tests.support.directed import (
    recorded_target,
    source_with_image_loader,
    use_available_checkpoint,
)
from tests.support.execution import REFERENCE_BYTES
from tests.support.fakes import Connector, FakeCatalogSource, UnreachableSource
from tests.support.proposals import (
    commit_parent,
    drop_surface_key,
    edit_template,
    freeze,
    set_surface,
)
from tests.support.recorded import recorded_catalog, recorded_source
from tests.support.targets import git, import_t2i

pytestmark = pytest.mark.usefixtures("isolated_git")

IMAGE = "input/refs/subject.png"
DIGEST = hashlib.sha256(REFERENCE_BYTES).hexdigest()
CFG_7: dict[str, object] = {"edits": [{"node_id": "3", "key": "cfg", "value": 7}]}


class Harness:
    """The platform under test beside the catalog it reads and the connections it opened."""

    def __init__(self, source: FakeCatalogSource) -> None:
        self.source = source
        self.connector = Connector(source)
        self.platform = DirectedPreparation(self.connector)

    def review(
        self, project: Path, request: dict[str, object], base: str = "HEAD"
    ) -> DirectedReview:
        return review(project, base, request, self.load)

    def load(self, _manifest: Manifest) -> Any:
        """The engine's loader: it checks at run time that the platform offers both operations."""
        return self.platform

    def prepare(
        self, directory: Path, project: Path, base: str | None, **changes: Any
    ) -> DomainPreparation:
        context = preparation_context(project, base, _manifest(project))
        return self.platform.prepare(directory, context.model_copy(update=changes))


def _manifest(project: Path) -> Manifest:
    return PluginContext.load_manifest_only(project).manifest


def head(project: Path) -> str:
    return git(project, "rev-parse", "HEAD")


@contextmanager
def candidate(project: Path, base: str | None = None) -> Iterator[Path]:
    """What the engine hands a platform: a detached checkout of the base, outside the project."""
    with detached_worktree(project, base or head(project)) as directory:
        yield directory


def project_with_available_resources(tmp_path: Path) -> Path:
    target = recorded_target(tmp_path)
    use_available_checkpoint(target)
    return target


def project_with_image(tmp_path: Path, *, tracked: bool) -> Path:
    """Image loader "10" bound to `IMAGE` as slot "subject"; `tracked` puts the image in Git."""
    target = recorded_target(tmp_path)
    use_available_checkpoint(target)
    add_image_loader(target, "10")
    declare_slots(target, ("subject", "10"), ("texture", "10"))
    write_bindings(target, ("subject", IMAGE, "the subject to match"))
    path = target / IMAGE
    path.parent.mkdir(parents=True)
    path.write_bytes(REFERENCE_BYTES)
    if not tracked:
        (target / ".gitignore").write_text("input/\n")
    commit_parent(target)
    return target


def codes(blockers: list[Blocker]) -> list[str]:
    return [blocker.code for blocker in blockers]


def tree(project: Path) -> tuple[str, str]:
    return git(project, "status", "--porcelain", "--ignored"), head(project)


# The same change from a literal request and from a file edit


def test_a_literal_request_is_reviewed_as_the_exact_change(tmp_path: Path) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())
    before = tree(project)

    result = harness.review(project, CFG_7)

    assert result.blockers == []
    assert result.targets == ["3.cfg"]
    assert [(f.path, f.change) for f in result.difference.files] == [
        ("surfaces/sampler.yaml", "modified")
    ]
    assert "-  cfg: 8\n+  cfg: 7\n" in result.difference.diff
    assert result.settings["3.cfg"] == 7
    assert result.settings["3.steps"] == 20
    assert result.inputs == []
    assert len(harness.source.requested) == 1  # one catalog snapshot judged the whole candidate
    assert tree(project) == before


def test_a_file_edit_prepares_to_the_same_result_as_the_literal_request(tmp_path: Path) -> None:
    project = project_with_available_resources(tmp_path)
    literal = Harness(recorded_source())
    by_file = Harness(recorded_source())
    reviewed = literal.review(project, CFG_7)

    with candidate(project) as checkout:
        set_surface(checkout, "sampler.yaml", "3", cfg=7)
        prepared = by_file.prepare(checkout, project, head(project))
        file_diff = git(checkout, "diff", "HEAD")

    assert reviewed.difference.diff.strip() == file_diff
    assert (reviewed.targets, reviewed.settings, reviewed.seed, reviewed.expected_work) == (
        prepared.targets,
        prepared.settings,
        prepared.seed,
        prepared.expected_work,
    )
    assert prepared.blockers == [] and reviewed.blockers == []
    assert len(by_file.source.requested) == 1


def test_a_baseline_names_no_effect(tmp_path: Path) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())

    with candidate(project) as checkout:
        prepared = harness.prepare(checkout, project, head(project))

    assert prepared.targets == [] and prepared.blockers == []


# A request that cannot be applied


@pytest.mark.parametrize(
    "request_",
    [
        {},
        {"edits": []},
        {"edits": [{"node_id": "3", "key": "cfg"}]},
        {"edits": [{"node_id": "3", "key": "cfg", "value": 7, "mode": "add"}]},
        {"edits": [{"node_id": 3, "key": "cfg", "value": 7}]},
        {"effect": "a warmer tint"},
        {"edits": [{"node_id": "3", "key": "cfg", "value": 7}], "effect": "x"},
    ],
    ids=["empty", "no_edits", "no_value", "extra_field", "number_id", "effect", "mixed"],
)
def test_a_malformed_request_is_refused_before_any_service_call(
    tmp_path: Path, request_: dict[str, object]
) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())
    before = tree(project)

    result = harness.review(project, request_)

    assert codes(result.blockers) == ["invalid_request"]
    assert result.difference.files == []
    assert harness.connector.urls == [] and harness.source.requested == []
    assert tree(project) == before


@pytest.mark.parametrize(
    ("edit", "named"),
    [
        ({"node_id": "99", "key": "cfg", "value": 7}, ["99"]),
        ({"node_id": "3", "key": "missing", "value": 1}, ["missing", "3"]),
        ({"node_id": "3", "key": "positive", "value": 1}, ["positive", "3"]),
    ],
    ids=["missing_node", "missing_input", "connection"],
)
def test_an_edit_the_workflow_cannot_take_is_an_actionable_blocker_and_changes_nothing(
    tmp_path: Path, edit: dict[str, object], named: list[str]
) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())

    result = harness.review(project, {"edits": [edit]})

    assert codes(result.blockers) == ["edit_refused"]
    assert all(name in result.blockers[0].message for name in named)
    assert result.difference.files == []
    assert harness.connector.urls == [] and harness.source.requested == []


def test_a_pinned_control_is_a_blocker_that_names_the_pin_and_keeps_its_value(
    tmp_path: Path,
) -> None:
    project = recorded_target(tmp_path)
    use_available_checkpoint(project)
    write_workflow_inputs(project, pins=[("3", "cfg", 8)])
    commit_parent(project)
    harness = Harness(recorded_source())

    result = harness.review(project, CFG_7)

    assert codes(result.blockers) == ["edit_refused"]
    assert "pinned" in result.blockers[0].message
    assert "workflow-inputs.yaml" in result.blockers[0].message
    assert result.difference.files == []
    assert harness.source.requested == []


def test_a_frozen_control_is_a_blocker_and_changes_nothing(tmp_path: Path) -> None:
    project = recorded_target(tmp_path)
    use_available_checkpoint(project)
    freeze(project, ("3", "cfg"))
    commit_parent(project)
    harness = Harness(recorded_source())

    result = harness.review(project, CFG_7)

    assert codes(result.blockers) == ["edit_refused"]
    assert "frozen" in result.blockers[0].message
    assert result.difference.files == []


def test_a_request_that_changes_nothing_is_the_engines_empty_change_and_never_prepared_twice(
    tmp_path: Path,
) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())

    result = harness.review(
        project, {"edits": [{"node_id": "3", "key": "cfg", "value": 8}]}
    )

    assert result.difference.files == []
    assert codes(result.blockers) == ["NO_CHANGE"]


# What a file edit may not take along


def test_a_file_edit_that_also_touches_a_protected_file_is_objected_to(tmp_path: Path) -> None:
    project = project_with_image(tmp_path, tracked=True)
    harness = Harness(source_with_image_loader())

    with candidate(project) as checkout:
        set_surface(checkout, "sampler.yaml", "3", cfg=7)
        write_bindings(checkout, ("subject", "input/other.png", "something else"))
        prepared = harness.prepare(checkout, project, head(project))

    assert "objection" in codes(prepared.blockers)
    assert any("bindings.yaml" in blocker.message for blocker in prepared.blockers)


def test_a_dangling_link_in_a_file_edit_is_objected_to(tmp_path: Path) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())

    with candidate(project) as checkout:
        template = checkout / "template.json"
        template.write_text(template.read_text().replace('"6"', '"60"', 1))
        prepared = harness.prepare(checkout, project, head(project))

    assert "objection" in codes(prepared.blockers)


# Resources


def test_a_missing_resource_names_its_input_and_leaves_the_candidate_reviewable(
    tmp_path: Path,
) -> None:
    project = recorded_target(tmp_path)  # its checkpoint is not installed
    harness = Harness(recorded_source())

    result = harness.review(project, CFG_7)

    assert codes(result.blockers) == ["missing_resource"]
    assert "ckpt_name" in result.blockers[0].message and "node 4" in result.blockers[0].message
    assert result.targets == ["3.cfg"] and result.difference.files != []


def test_unreadable_node_descriptions_are_a_discovery_blocker_not_a_missing_resource(
    tmp_path: Path,
) -> None:
    project = project_with_available_resources(tmp_path)
    platform = DirectedPreparation(Connector(UnreachableSource(ComfyOptError("comfy_error", "x"))))

    result = review(project, "HEAD", CFG_7, lambda _m: cast(Any, platform))

    assert codes(result.blockers) == ["discovery_failed"]


# Reference images


def test_an_image_never_added_to_git_is_the_input_the_original_project_holds(
    tmp_path: Path,
) -> None:
    project = project_with_image(tmp_path, tracked=False)
    harness = Harness(source_with_image_loader())

    result = harness.review(project, CFG_7)

    assert [(i.slot, i.path, i.sha256) for i in result.inputs] == [("subject", IMAGE, DIGEST)]
    assert codes(result.blockers) == ["missing_image"]  # "texture" has no binding
    assert "texture" in result.blockers[0].message


def test_a_tracked_image_is_the_input_and_an_unbound_slot_is_a_distinct_blocker(
    tmp_path: Path,
) -> None:
    project = project_with_image(tmp_path, tracked=True)
    harness = Harness(source_with_image_loader())

    result = harness.review(project, CFG_7)

    assert [(i.slot, i.path, i.sha256) for i in result.inputs] == [("subject", IMAGE, DIGEST)]
    assert codes(result.blockers) == ["missing_image"]


def test_a_newer_project_image_never_stands_in_for_the_selected_versions_image(
    tmp_path: Path,
) -> None:
    project = project_with_image(tmp_path, tracked=True)
    older = head(project)
    (project / IMAGE).write_bytes(b"a newer image")
    commit_parent(project)
    harness = Harness(source_with_image_loader())

    result = harness.review(project, CFG_7, base=older)

    assert "image_changed" in codes(result.blockers)
    blocker = next(b for b in result.blockers if b.code == "image_changed")
    assert "subject" in blocker.message


def test_an_edited_project_image_that_the_version_lacks_is_not_the_selected_image(
    tmp_path: Path,
) -> None:
    project = project_with_image(tmp_path, tracked=True)
    (project / IMAGE).write_bytes(b"edited after it was committed")
    harness = Harness(source_with_image_loader())

    result = harness.review(project, CFG_7)

    assert "image_changed" in codes(result.blockers)


# Seeds and expected work


def seeded(tmp_path: Path, *, pin: Any = None, extra_output: bool = False) -> Path:
    project = recorded_target(tmp_path)
    use_available_checkpoint(project)
    if pin is not None:
        write_workflow_inputs(project, pins=[("3", "seed", pin)])
    if extra_output:
        add_node(project, "30", "SaveImage", {"filename_prefix": "two"})
    commit_parent(project)
    return project


def baseline(harness: Harness, project: Path, **changes: Any) -> DomainPreparation:
    with candidate(project) as checkout:
        return harness.prepare(checkout, project, head(project), **changes)


def test_an_undetermined_seed_is_a_draw_and_every_replica_is_a_submission(
    tmp_path: Path,
) -> None:
    project = seeded(tmp_path)
    harness = Harness(recorded_source())
    config = _manifest(project).model_copy(update={"platform_config": {"seed_replicas": 3}})

    prepared = baseline(harness, project, manifest=config)

    assert prepared.seed == {"3.seed": "draw"}
    assert prepared.expected_work == Work(submissions=3, replicas=3, outputs=3)
    assert "3.seed" not in prepared.settings


def test_a_pinned_zero_seed_is_a_literal_and_needs_one_replica(tmp_path: Path) -> None:
    project = seeded(tmp_path, pin=0)
    harness = Harness(recorded_source())

    prepared = baseline(harness, project)

    assert prepared.seed == {"3.seed": 0}
    assert prepared.expected_work == Work(submissions=1, replicas=1, outputs=1)


def test_a_surface_override_of_the_seed_is_a_literal(tmp_path: Path) -> None:
    project = recorded_target(tmp_path)
    use_available_checkpoint(project)
    set_surface(project, "sampler.yaml", "3", seed=7)
    commit_parent(project)
    harness = Harness(recorded_source())

    assert baseline(harness, project).seed == {"3.seed": 7}


def test_every_save_node_is_an_expected_output_of_every_replica(tmp_path: Path) -> None:
    project = seeded(tmp_path, pin=5, extra_output=True)
    harness = Harness(recorded_source())

    prepared = baseline(harness, project)

    assert prepared.expected_work == Work(submissions=1, replicas=1, outputs=2)


def test_seed_inputs_whose_names_only_join_alike_stay_distinct(tmp_path: Path) -> None:
    project = recorded_target(tmp_path)
    use_available_checkpoint(project)
    add_node(project, "40", "Dotted", {"a.seed": 1})
    add_node(project, "40.a", "Dotted", {"seed": 2})
    write_workflow_inputs(project, pins=[("40", "a.seed", 1), ("40.a", "seed", 2)])
    commit_parent(project)
    dotted = node_spec(
        "Dotted",
        widget("a.seed", control_after_generate=True),
        widget("seed", control_after_generate=True),
    )
    nodes = {**recorded_catalog().nodes, "Dotted": dotted}
    harness = Harness(FakeCatalogSource(NodeCatalog(nodes=nodes)))

    prepared = baseline(harness, project)

    assert len({location for location in prepared.seed if location != "3.seed"}) == 2
    assert prepared.seed["3.seed"] == "draw"
    assert sorted(v for v in prepared.seed.values() if isinstance(v, int)) == [1, 2]


# Standalone evaluation: no selected base and possibly no commit


@pytest.mark.parametrize("repository", [False, True], ids=["no_repository", "no_commit"])
def test_a_fresh_import_with_no_commit_prepares_its_working_files(
    tmp_path: Path, repository: bool
) -> None:
    project, _ = import_t2i(tmp_path)
    shutil.rmtree(project / ".git")  # the import committed; a fresh one has no history at all
    if repository:
        git(project, "init", "--quiet")
    set_surface(project, "model.yaml", "4", ckpt_name="Illustrious-XL-v2.0.safetensors")
    harness = Harness(recorded_source())
    files = {p: p.read_bytes() for p in project.rglob("*") if p.is_file() and ".git" not in p.parts}

    prepared = harness.prepare(project, project, None)

    assert prepared.blockers == [] and prepared.targets == []
    assert prepared.settings["3.cfg"] == 8
    assert prepared.seed == {"3.seed": "draw"}
    assert prepared.expected_work == Work(submissions=4, replicas=4, outputs=4)
    assert len(harness.source.requested) == 1
    assert files == {p: p.read_bytes() for p in files}


def test_standalone_preparation_reports_a_missing_resource_and_an_untracked_image(
    tmp_path: Path,
) -> None:
    project, _ = import_t2i(tmp_path)  # its checkpoint is not installed
    add_image_loader(project, "10")
    declare_slots(project, ("subject", "10"))
    place_image(project, IMAGE)
    write_bindings(project, ("subject", IMAGE, "the subject to match"))
    harness = Harness(source_with_image_loader())

    prepared = harness.prepare(project, project, None)

    assert "missing_resource" in codes(prepared.blockers)
    assert prepared.inputs == {"subject": IMAGE}


def test_a_workflow_with_no_seed_input_has_an_empty_policy_and_one_replica(
    tmp_path: Path,
) -> None:
    project = recorded_target(tmp_path)
    use_available_checkpoint(project)
    edit_template(project, lambda template: template["3"]["inputs"].pop("seed"))
    drop_surface_key(project, "sampler.yaml", "3", "seed")
    commit_parent(project)
    harness = Harness(recorded_source())

    prepared = baseline(harness, project)

    assert prepared.seed == {}
    assert prepared.expected_work == Work(submissions=1, replicas=1, outputs=1)


# Where the service is and what reaches it


def test_only_the_declared_scaffold_address_selects_the_service(tmp_path: Path) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())

    with candidate(project) as checkout:
        harness.prepare(checkout, project, head(project), env={"COMFYUI_URL": "http://gpu:9"})
        harness.prepare(checkout, project, head(project), env={"ANALYST_KEY": "secret"})

    assert harness.connector.urls == ["http://gpu:9", "http://localhost:8188"]


def test_an_unreachable_service_halts_preparation_without_releasing_the_address_credentials(
    tmp_path: Path,
) -> None:
    project = project_with_available_resources(tmp_path)
    harness = Harness(recorded_source())
    harness.platform = DirectedPreparation(
        Connector(fail=ComfyUnreachableError("connection refused"))
    )

    with candidate(project) as checkout, pytest.raises(PlatformFailure) as raised:
        harness.prepare(
            checkout, project, head(project), env={"COMFYUI_URL": "http://user:secret@gpu:9/p"}
        )

    assert str(raised.value) == "ComfyUI is unreachable at gpu:9"


def test_a_malformed_workflow_stops_preparation_with_a_fixed_message(tmp_path: Path) -> None:
    project = project_with_available_resources(tmp_path)
    (project / "template.json").write_text("not json")
    commit_parent(project)
    harness = Harness(recorded_source())

    with candidate(project) as checkout, pytest.raises(PlatformFailure) as raised:
        harness.prepare(checkout, project, head(project))

    assert str(raised.value) == "preparation failed (invalid_template)"


def test_the_registered_platform_offers_neither_operation_until_execution_does() -> None:
    """The engine takes a platform with both operations for directed work. Registering these
    before execution is wired would make every installed client run an incomplete platform; the
    child that wires execution replaces this check with the registration of both."""
    from clo.adapters.base import DomainPlatform, RequestEditor
    from clo.adapters.registry import load_adapter

    from comfy_opt.adapter import ComfyOptPlatformAdapter

    manifest = Manifest.model_validate({"id": "x", "name": "x", "platform": "comfy-opt"})
    registered = load_adapter(manifest)

    assert isinstance(registered, ComfyOptPlatformAdapter)
    assert not isinstance(registered, DomainPlatform | RequestEditor)
    assert isinstance(DirectedPreparation(), DomainPlatform)
    assert isinstance(DirectedPreparation(), RequestEditor)
