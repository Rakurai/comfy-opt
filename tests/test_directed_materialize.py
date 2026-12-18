"""The gate between an approved change and its submission, exercised without any dispatch.

`materialize` is what dispatch will call before it contacts the service, so a refusal here is a
zero-submission outcome and what it returns is the graph that would be submitted. The scripted
service is only the node catalog; the shared execution examples cover the same refusals end to end
once dispatch exists.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import Candidate, SetControl
from comfy_opt.core.assembler import assemble_target
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.directed_run import Approval, Materialized, Refusal, approve, materialize
from tests.support.checks import write_goal
from tests.support.execution import REFERENCE_BYTES, TINT, Driver, Ids, ScriptedComfy
from tests.support.proposals import commit_parent, set_surface
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

IDS = Ids()


def grant(driver: Driver, ids: Ids = IDS, **changes: Any) -> Approval:
    terms: dict[str, Any] = {**ids.kwargs(), **driver.request(), **changes}
    return approve(driver.candidate(), **terms)


def grant_for(driver: Driver, candidate: Candidate) -> Approval:
    terms: dict[str, Any] = {**IDS.kwargs(), **driver.request()}
    return approve(candidate, **terms)


def present(
    driver: Driver,
    approval: Approval | None,
    ids: Ids = IDS,
    *,
    edits: tuple[SetControl, ...] = (TINT,),
    **changes: Any,
) -> Materialized:
    terms: dict[str, Any] = {**ids.kwargs(), **driver.request(), **changes}
    return materialize(driver.target, driver.service, approval, edits=edits, **terms)


def refusal(driver: Driver, approval: Approval | None, **kwargs: Any) -> Refusal:
    with pytest.raises(Refusal) as raised:
        present(driver, approval, **kwargs)
    assert raised.value.objections and all(raised.value.objections)
    return raised.value


def move_base(driver: Driver) -> None:
    set_surface(driver.target, "sampler.yaml", "3", cfg=7)
    commit_parent(driver.target)


def change_input(driver: Driver) -> None:
    (driver.target / "input" / "ref.png").write_bytes(b"\x89PNG another image")


def lose_checkpoint(driver: Driver) -> None:
    driver.service.checkpoints = ("another.safetensors",)


def edit_tint_file(driver: Driver) -> None:
    set_surface(driver.target, "misc.yaml", "20", strength=0.9)


# Nothing is materialized without current, matching authority


@pytest.mark.parametrize(
    ("tamper", "presented"),
    [
        pytest.param(move_base, {}, id="base_moved"),
        pytest.param(change_input, {}, id="input_changed"),
        pytest.param(lose_checkpoint, {}, id="resource_gone"),
        pytest.param(None, {"edits": (SetControl(node_id="20", key="strength", value=0.9),)},
                     id="edit_modified"),
        pytest.param(None, {"edits": ()}, id="edit_dropped"),
        pytest.param(None, {"scope": ("20", "3")}, id="scope_widened"),
        pytest.param(None, {"scope": ()}, id="scope_absent"),
        pytest.param(None, {"seeds": ({"3.seed": 43},)}, id="seeds_changed"),
        pytest.param(
            None,
            {"replicas": 2, "seeds": ({"3.seed": 42}, {"3.seed": 43})},
            id="more_replicas",
        ),
        pytest.param(None, {"budget": 2}, id="budget_raised"),
        pytest.param(None, {"outputs": 2}, id="outputs_changed"),
        pytest.param(None, {"inputs": {"subject": "0" * 64}}, id="input_identity_changed"),
        pytest.param(None, {"operation_id": "op-2"}, id="another_operation"),
    ],
)
def test_a_changed_grant_or_world_materializes_nothing(
    tmp_path: Path,
    tamper: Callable[[Driver], None] | None,
    presented: Mapping[str, Any],
) -> None:
    driver = Driver(tmp_path)
    approval = grant(driver)
    head = git(driver.target, "rev-parse", "HEAD")
    if tamper is not None:
        tamper(driver)
        head = git(driver.target, "rev-parse", "HEAD")
    kwargs = dict(presented)
    ids = Ids(kwargs.pop("operation_id", "op-1")) if "operation_id" in presented else IDS

    refusal(driver, approval, ids=ids, **kwargs)

    assert driver.service.enqueue_calls == 0 and driver.service.uploads == []
    assert git(driver.target, "rev-parse", "HEAD") == head


def test_no_approval_materializes_nothing(tmp_path: Path) -> None:
    refusal(Driver(tmp_path), None)


def test_an_earlier_approval_does_not_cover_another_iteration_or_attempt(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    earlier = grant(driver)

    refusal(driver, earlier, ids=Ids("op-1", "iter-3", "attempt-3"))


def test_a_ready_candidate_is_not_a_grant(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    assert driver.candidate().ready
    narrow = grant(driver, scope=())

    refusal(driver, narrow, scope=())


@pytest.mark.parametrize(
    "terms",
    [
        {"replicas": 2, "seeds": ({"3.seed": 42}, {"3.seed": 43}), "budget": 2},
        {"budget": 0},
        {"outputs": 0},
        {"seeds": ({"3.seed": True},)},
        {"seeds": ()},
    ],
    ids=["two_replicas", "no_budget", "no_outputs", "boolean_seed", "no_seeds"],
)
def test_a_grant_the_gate_cannot_honour_is_not_issued(
    tmp_path: Path, terms: Mapping[str, Any]
) -> None:
    driver = Driver(tmp_path)

    with pytest.raises(Refusal) as raised:
        grant(driver, **terms)

    assert raised.value.objections


@pytest.mark.parametrize(
    "edits",
    [
        (SetControl(node_id="3", key="cfg", value=5),),
        (SetControl(node_id="20", key="strength", value=9),),
    ],
    ids=["outside_scope", "outside_range"],
)
def test_an_invalid_candidate_cannot_be_approved(
    tmp_path: Path, edits: tuple[SetControl, ...]
) -> None:
    driver = Driver(tmp_path)

    with pytest.raises(Refusal) as raised:
        grant_for(driver, driver.candidate(edits))

    assert raised.value.objections


def test_a_review_blocked_by_a_missing_resource_cannot_be_approved(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    lose_checkpoint(driver)

    with pytest.raises(Refusal):
        grant(driver)


def test_an_approved_output_count_the_graph_does_not_save_is_refused(tmp_path: Path) -> None:
    driver = Driver(tmp_path)

    refusal(driver, grant(driver, outputs=2), outputs=2)


def test_a_seed_the_graph_does_not_have_or_a_missing_one_is_refused(tmp_path: Path) -> None:
    driver = Driver(tmp_path)

    for seeds in ({"3.seed": 42, "9.seed": 1}, {}):
        with pytest.raises(Refusal):
            present(driver, grant(driver, seeds=(seeds,)), seeds=(seeds,))


def test_a_goal_pin_is_not_replaced_by_an_approved_seed(tmp_path: Path) -> None:
    driver = Driver(tmp_path, reference=False)
    write_goal(driver.target, pinned_inputs=[{"node_id": "3", "key": "seed", "value": 7}])
    commit_parent(driver.target)

    refusal(driver, grant(driver))


# What is materialized is exactly the reviewed graph


def test_the_graph_is_the_reviewed_one_with_the_tint_and_the_approved_seed(tmp_path: Path) -> None:
    driver = Driver(tmp_path)
    head = git(driver.target, "rev-parse", "HEAD")
    template = assemble_target(driver.target)
    approval = grant(driver)

    made = present(driver, approval)

    wanted = copy.deepcopy(template)
    wanted["20"]["inputs"]["strength"] = 0.15
    wanted["3"]["inputs"]["seed"] = 42
    assert made.graph == wanted
    assert made.approval == approval
    assert [(c.node_id, c.key, c.after) for c in made.difference.controls] == [
        ("20", "strength", 0.15)
    ]
    assert git(driver.target, "rev-parse", "HEAD") == head
    assert git(driver.target, "status", "--porcelain") == ""
    assert assemble_target(driver.target) == template


def test_the_reference_is_the_approved_bytes_and_is_wired_only_by_the_stored_name(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)

    made = present(driver, grant(driver))

    (upload,) = made.uploads
    assert (upload.slot, upload.node_id) == ("subject", "11")
    assert upload.content == REFERENCE_BYTES
    assert upload.name == "ref.png"
    assert upload.sha256 == hashlib.sha256(REFERENCE_BYTES).hexdigest()
    assert made.graph["11"]["inputs"]["image"] == "example.png"
    assert made.wired({"11": "stored-ref.png"})["11"]["inputs"]["image"] == "stored-ref.png"
    assert made.graph["11"]["inputs"]["image"] == "example.png"
    assert driver.service.uploads == []


def test_a_goal_free_tint_materializes_without_inputs_or_a_goal_file(tmp_path: Path) -> None:
    driver = Driver(tmp_path, reference=False)
    assert not (driver.target / "goal.yaml").exists()

    made = present(driver, grant(driver))

    assert made.uploads == ()
    assert made.graph["20"]["inputs"]["strength"] == 0.15
    assert made.graph["3"]["inputs"]["seed"] == 42
    assert "11" not in made.graph


# What is materialized is what was judged, whatever changes while it is made


class Interfering(ScriptedComfy):
    """A service whose catalog answer, once armed, runs `action` first: the world moves during
    discovery, after the change was read."""

    def __init__(self) -> None:
        super().__init__()
        self.action: Callable[[], None] | None = None

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        if self.action is not None:
            action, self.action = self.action, None
            action()
        return super().node_catalog(class_types)


def present_while(
    driver: Driver, service: Interfering, approval: Approval, action: Callable[[], None]
) -> Materialized:
    """Materialize `approval` with `action` running inside the catalog answer that follows the
    change being read. The terms are gathered first, so no other discovery meets the action."""
    terms: dict[str, Any] = {**IDS.kwargs(), **driver.request()}
    service.action = action
    return materialize(driver.target, service, approval, edits=(TINT,), **terms)


def test_a_file_changed_during_discovery_is_not_materialized(tmp_path: Path) -> None:
    service = Interfering()
    driver = Driver(tmp_path, service)
    approval = grant(driver)
    judged = assemble_target(driver.target)["3"]["inputs"]["steps"]

    made = present_while(
        driver,
        service,
        approval,
        lambda: set_surface(driver.target, "sampler.yaml", "3", steps=judged + 13),
    )

    assert made.graph["3"]["inputs"]["steps"] == judged
    assert assemble_target(driver.target)["3"]["inputs"]["steps"] == judged + 13


def test_an_image_changed_during_discovery_is_uploaded_as_approved(tmp_path: Path) -> None:
    service = Interfering()
    driver = Driver(tmp_path, service)
    approval = grant(driver)

    made = present_while(driver, service, approval, lambda: change_input(driver))

    (upload,) = made.uploads
    assert upload.content == REFERENCE_BYTES
    assert upload.sha256 == hashlib.sha256(REFERENCE_BYTES).hexdigest()


def test_the_catalog_is_read_once_for_the_review_and_the_seeds(tmp_path: Path) -> None:
    service = Interfering()
    driver = Driver(tmp_path, service)
    approval = grant(driver)
    asked: list[Collection[str]] = []

    present_while(driver, service, approval, lambda: asked.append(()))
    service.action = None
    terms: dict[str, Any] = {**IDS.kwargs(), **driver.request()}
    before = len(asked)
    original = service.node_catalog

    def counted(class_types: Collection[str]) -> NodeCatalog:
        asked.append(class_types)
        return original(class_types)

    service.node_catalog = counted  # type: ignore[method-assign]
    materialize(driver.target, service, approval, edits=(TINT,), **terms)

    assert len(asked) - before == 1


def test_the_approved_seed_is_the_callers_even_when_zero_or_unlike_the_version(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)
    set_surface(driver.target, "sampler.yaml", "3", seed=0)
    commit_parent(driver.target)
    head = git(driver.target, "rev-parse", "HEAD")
    assert assemble_target(driver.target)["3"]["inputs"]["seed"] == 0

    kept: dict[str, Any] = {"seeds": ({"3.seed": 0},)}
    assert present(driver, grant(driver, **kept), **kept).graph["3"]["inputs"]["seed"] == 0

    chosen: dict[str, Any] = {"seeds": ({"3.seed": 7},)}
    made = present(driver, grant(driver, **chosen), **chosen)
    assert made.graph["3"]["inputs"]["seed"] == 7
    assert [c.key for c in made.difference.controls] == ["strength"]
    assert assemble_target(driver.target)["3"]["inputs"]["seed"] == 0
    assert git(driver.target, "rev-parse", "HEAD") == head
    assert git(driver.target, "status", "--porcelain") == ""
