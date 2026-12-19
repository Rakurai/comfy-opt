"""Writing a reviewed control change into a disposable candidate checkout of the project.

The production operation, `write_change`, writes into a checkout its caller supplies, before and
without any discovery: it judges only what the files and the caller's grant can show, and the
catalog's judgement comes afterwards from preparing the written checkout. The `candidate_checkout`
fixture below plays the engine as the caller: it creates the detached checkout with the installed
Git lifecycle, writes, issues the actual Git difference, prepares the written checkout once and
discards it. The tests assert what an operator or a scripted search can observe in Git and in the
files.
"""

from __future__ import annotations

import copy
import socket
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import Candidate, SetControl, prepare_change
from comfy_opt.core.assembler import assemble_with_pins
from tests.support.checks import write_goal
from tests.support.detached import detached, plan, write_literal
from tests.support.directed import (
    recorded_target,
    source_with_image_loader,
    two_image_slots_one_bound,
    use_available_checkpoint,
)
from tests.support.execution import APPROVED_SEED, SCOPE, TINT, Driver
from tests.support.proposals import commit_parent, freeze, mentions, set_surface
from tests.support.recorded import recorded_source
from tests.support.targets import git, load_yaml

pytestmark = pytest.mark.usefixtures("isolated_git")

CFG_7 = SetControl(node_id="3", key="cfg", value=7)


@dataclass(frozen=True)
class Made:
    checkout: Path
    diff: str
    objections: tuple[str, ...]
    """What the offline write objected to; none means the checkout's files hold the edits."""
    candidate: Candidate
    """The written checkout as prepared afterwards, with the catalog's judgement."""


@contextmanager
def candidate_checkout(
    target: Path, source: Any, before: Callable[[Path], None] | None = None, **request: Any
) -> Iterator[Made]:
    """A detached checkout of `target`'s committed version holding `request`'s edits as files.

    `before` first changes the checkout's files, as an engine's earlier edits would. `source`
    is asked only after the write, once, to prepare the written checkout.
    """
    with detached(target) as checkout:
        if before is not None:
            before(checkout)
        objections = write_literal(checkout, **request)
        diff = subprocess.run(
            ["git", "-C", str(checkout), "diff", "HEAD"], capture_output=True, text=True, check=True
        ).stdout
        candidate = prepare_change(
            checkout,
            source,
            scope=request["scope"],
            platform_policy=request.get("platform_policy"),
        )
        yield Made(checkout, diff, objections, candidate)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The recorded text-to-image project at an available checkpoint, with no goal file."""
    target = recorded_target(tmp_path)
    use_available_checkpoint(target)
    (target / "goal.yaml").unlink()
    commit_parent(target)
    return target


def settled(target: Path) -> tuple[str, ...]:
    """What the project's history and working state are: head, every ref, checkouts, changes."""
    return (
        git(target, "rev-parse", "HEAD"),
        git(target, "for-each-ref"),
        git(target, "worktree", "list", "--porcelain"),
        git(target, "status", "--porcelain"),
    )


def changed_lines(diff: str) -> list[str]:
    return [
        line for line in diff.splitlines()
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]


def graph_with(target: Path, **changes: dict[str, Any]) -> dict[str, Any]:
    """The project's effective graph with `changes` (node id to inputs) set over it."""
    graph: dict[str, Any] = copy.deepcopy(assemble_with_pins(target, ()))
    for node_id, inputs in changes.items():
        graph[node_id]["inputs"].update(inputs)
    return graph


def scope(*nodes: str) -> list[str]:
    return list(nodes)


# One change, as the lines an operator reviews


def test_a_literal_change_is_one_reviewed_line_that_survives_discarding_the_checkout(
    project: Path, tmp_path: Path
) -> None:
    before = settled(project)
    base = git(project, "rev-parse", "HEAD")
    wanted = graph_with(project, **{"3": {"cfg": 7}})

    with candidate_checkout(project, recorded_source(), scope=scope("3"), edits=[CFG_7]) as made:
        checkout = made.checkout
        diff = made.diff
        assert git(checkout, "rev-parse", "--abbrev-ref", "HEAD") == "HEAD"  # detached
        assert git(checkout, "rev-parse", "HEAD") == base
        assert git(checkout, "diff", "HEAD", "--name-only") == "surfaces/sampler.yaml"
        assert changed_lines(diff) == ["-  cfg: 8", "+  cfg: 7"]
        persisted = load_yaml(checkout / "surfaces" / "sampler.yaml")["3"]
        assert persisted["cfg"] == 7 and type(persisted["cfg"]) is int
        assert assemble_with_pins(checkout, ()) == wanted
        assert made.candidate.ready
        (change,) = made.candidate.difference.controls
        assert (change.node_id, change.key, change.before, change.after) == ("3", "cfg", 8, 7)
    assert not checkout.exists()
    assert settled(project) == before

    # Read back from the retained difference alone, on a copy that never saw the checkout.
    reopened = tmp_path / "reopened"
    git(tmp_path, "clone", "--quiet", str(project), str(reopened))
    (tmp_path / "candidate.diff").write_text(diff)
    git(reopened, "apply", str(tmp_path / "candidate.diff"))
    assert assemble_with_pins(reopened, ()) == wanted


@pytest.mark.parametrize(
    ("edit", "file", "value"),
    [
        pytest.param(CFG_7, "sampler.yaml", 7, id="cfg"),
        pytest.param(
            SetControl(node_id="9", key="filename_prefix", value="tint"),
            "misc.yaml",
            "tint",
            id="another_file",
        ),
        pytest.param(SetControl(node_id="3", key="seed", value=0), "sampler.yaml", 0, id="zero"),
    ],
)
def test_each_editable_setting_is_persisted_in_its_own_file_and_a_zero_stays_zero(
    project: Path, edit: SetControl, file: str, value: Any
) -> None:
    wanted = graph_with(project, **{edit.node_id: {edit.key: value}})

    with candidate_checkout(
        project, recorded_source(), scope=scope(edit.node_id), edits=[edit]
    ) as made:
        persisted = load_yaml(made.checkout / "surfaces" / file)[edit.node_id][edit.key]
        assert git(made.checkout, "diff", "HEAD", "--name-only") == f"surfaces/{file}"
        assert persisted == value and type(persisted) is type(value)
        assert assemble_with_pins(made.checkout, ()) == wanted
        assert made.candidate.ready


@pytest.mark.parametrize("edits", [[], [SetControl(node_id="3", key="cfg", value=8)]],
                         ids=["no_edit", "same_value"])
def test_a_ready_unchanged_repeat_writes_an_empty_edit(project: Path, edits: list[Any]) -> None:
    with candidate_checkout(project, recorded_source(), scope=scope("3"), edits=edits) as made:
        assert made.diff == ""
        assert git(made.checkout, "status", "--porcelain") == ""
        assert made.candidate.ready
        assert made.candidate.difference.controls == ()


# One preparation, whichever way the change arrives


def test_the_preview_the_written_files_and_an_independent_file_edit_agree(project: Path) -> None:
    preview = prepare_change(project, recorded_source(), scope=scope("3"), edits=[CFG_7])
    assert git(project, "status", "--porcelain") == ""  # the preview is read-only
    assert [(c.node_id, c.key) for c in preview.difference.controls] == [("3", "cfg")]

    with candidate_checkout(project, recorded_source(), scope=scope("3"), edits=[CFG_7]) as made:
        reopened = prepare_change(made.checkout, recorded_source(), scope=scope("3"))
        assert made.candidate == preview
        assert reopened == preview

    set_surface(project, "sampler.yaml", "3", cfg=7)  # the same change, as an SDK would write it
    assert prepare_change(project, recorded_source(), scope=scope("3")) == preview


def test_the_approved_render_and_the_reopened_candidate_agree_and_no_draw_is_saved(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path, reference=False)
    with detached(driver.target) as written:
        assert write_literal(written, scope=SCOPE, edits=[TINT]) == ()
        rendered = plan(written, driver.service, driver.target)
    base_seed = assemble_with_pins(driver.target, ())["3"]["inputs"]["seed"]

    with candidate_checkout(driver.target, driver.service, scope=SCOPE, edits=[TINT]) as made:
        reopened = assemble_with_pins(made.checkout, ())
        assert changed_lines(made.diff) == ["-  strength: 0.0", "+  strength: 0.15"]
        controls = made.candidate.difference.controls
        assert [(c.node_id, c.key) for c in controls] == [("20", "strength")]
        assert rendered.targets == ("20.strength",)

    assert reopened["3"]["inputs"]["seed"] == base_seed != APPROVED_SEED
    reopened["3"]["inputs"]["seed"] = APPROVED_SEED  # the render's only other difference
    assert rendered.staged.graph == reopened


# What cannot be written


def bind_an_image(target: Path) -> None:
    two_image_slots_one_bound(target)


def pin_cfg(target: Path) -> None:
    write_goal(target, pinned_inputs=[{"node_id": "3", "key": "cfg", "value": 8}])
    commit_parent(target)


def freeze_cfg(target: Path) -> None:
    freeze(target, ("3", "cfg"))
    commit_parent(target)


@pytest.mark.parametrize(
    ("arrange", "edit", "granted"),
    [
        pytest.param(None, SetControl(node_id="3", key="steps", value=30), "8", id="out_of_scope"),
        pytest.param(None, SetControl(node_id="8", key="samples", value=1), "8", id="link"),
        pytest.param(None, SetControl(node_id="3", key="no_such", value=1), "3", id="no_input"),
        pytest.param(
            bind_an_image, SetControl(node_id="10", key="image", value="other.png"), "10",
            id="bound_image",
        ),
        pytest.param(pin_cfg, SetControl(node_id="3", key="cfg", value=2), "3", id="pinned"),
        pytest.param(freeze_cfg, SetControl(node_id="3", key="cfg", value=5), "3", id="frozen"),
    ],
)
def test_a_request_the_preparation_objects_to_writes_nothing(
    project: Path, arrange: Callable[[Path], None] | None, edit: SetControl, granted: str
) -> None:
    if arrange:
        arrange(project)
    source = source_with_image_loader()
    asked: dict[str, Any] = {"scope": scope(granted), "edits": [edit]}
    objected = prepare_change(project, source, **asked).objections
    assert objected
    before = settled(project)

    with candidate_checkout(project, source, **asked) as made:
        assert made.objections == objected  # the one validation, judged before any discovery
        assert made.diff == ""
        assert git(made.checkout, "status", "--porcelain") == ""  # no file carries any edit

    assert settled(project) == before


def test_one_invalid_edit_withholds_a_valid_edit_in_the_same_request(project: Path) -> None:
    link = SetControl(node_id="8", key="samples", value=1)

    with candidate_checkout(
        project, recorded_source(), scope=scope("3", "8"), edits=[CFG_7, link]
    ) as made:
        assert made.objections
        assert made.diff == ""
        assert assemble_with_pins(made.checkout, ()) == assemble_with_pins(project, ())


@pytest.mark.parametrize(
    ("arrange", "conflict", "granted", "named"),
    [
        pytest.param(
            pin_cfg, SetControl(node_id="3", key="cfg", value=2), ("3",), ("3", "cfg", "pinned"),
            id="pin",
        ),
        pytest.param(
            bind_an_image, SetControl(node_id="10", key="image", value="other.png"), ("3", "10"),
            ("10", "image", "bound"), id="bound_value",
        ),
    ],
)
def test_a_conflicting_pin_or_bound_value_names_its_input_and_no_part_of_the_request_is_applied(
    project: Path,
    arrange: Callable[[Path], None],
    conflict: SetControl,
    granted: tuple[str, ...],
    named: tuple[str, ...],
) -> None:
    arrange(project)
    steps = SetControl(node_id="3", key="steps", value=30)

    with candidate_checkout(
        project, source_with_image_loader(), scope=scope(*granted), edits=[steps, conflict]
    ) as made:
        assert mentions(made.objections, *named)
        assert made.diff == ""
        assert git(made.checkout, "status", "--porcelain") == ""
        assert load_yaml(made.checkout / "surfaces" / "sampler.yaml")["3"]["steps"] == 20


# Before and without discovery


def test_a_literal_change_is_written_without_any_discovery_or_service_call(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        raise AssertionError("writing a literal change reached for a service")

    monkeypatch.setattr(socket.socket, "connect", refuse)

    with detached(project) as checkout:
        assert write_literal(checkout, scope=scope("3"), edits=[CFG_7]) == ()
        assert changed_lines(git(checkout, "diff", "HEAD")) == ["-  cfg: 8", "+  cfg: 7"]


def test_a_value_only_the_catalog_can_judge_is_written_and_the_caller_may_decline_it(
    project: Path,
) -> None:
    before = settled(project)
    below_range = SetControl(node_id="3", key="steps", value=0)

    with candidate_checkout(
        project, recorded_source(), scope=scope("3"), edits=[below_range]
    ) as made:
        assert made.objections == ()
        assert changed_lines(made.diff) == ["-  steps: 20", "+  steps: 0"]
        assert mentions(made.candidate.objections, "3", "steps", "range")
        assert not made.candidate.ready

    assert settled(project) == before


# A setting another file overrides


def test_a_setting_that_a_later_surface_file_overrides_is_changed_where_it_wins(
    project: Path,
) -> None:
    (project / "surfaces" / "zz_override.yaml").write_text("'3':\n  cfg: 8\n  denoise: 1\n")
    commit_parent(project)
    steps = SetControl(node_id="3", key="steps", value=30)
    wanted = graph_with(project, **{"3": {"cfg": 7, "steps": 30}})

    with candidate_checkout(
        project, recorded_source(), scope=scope("3"), edits=[CFG_7, steps]
    ) as made:
        assert made.candidate.objections == ()
        assert assemble_with_pins(made.checkout, ()) == wanted  # cfg is 7 in the graph
        winner = load_yaml(made.checkout / "surfaces" / "zz_override.yaml")["3"]
        assert winner == {"cfg": 7, "denoise": 1}
        assert load_yaml(made.checkout / "surfaces" / "sampler.yaml")["3"]["steps"] == 30
        assert sorted(
            (c.node_id, c.key, c.before, c.after) for c in made.candidate.difference.controls
        ) == [("3", "cfg", 8, 7), ("3", "steps", 20, 30)]


# Text the operator wrote around the change

HAND_EDITED = (
    "# tuned by hand\n"
    "'3':\n"
    "  seed: 1   # keep\n"
    "  steps: 20\n"
    "  cfg: 8  # classifier-free guidance, operator note\n"
    "  denoise: 1.0\n"
)


def test_a_hand_edited_surface_file_keeps_its_comments_and_other_entries(project: Path) -> None:
    (project / "surfaces" / "sampler.yaml").write_text(HAND_EDITED)
    commit_parent(project)

    with candidate_checkout(project, recorded_source(), scope=scope("3"), edits=[CFG_7]) as made:
        assert made.candidate.objections == ()
        assert changed_lines(made.diff) == [
            "-  cfg: 8  # classifier-free guidance, operator note",
            "+  cfg: 7  # classifier-free guidance, operator note",
        ]


def test_an_edit_that_cannot_be_made_in_place_is_refused_before_any_file_is_written(
    project: Path,
) -> None:
    (project / "surfaces" / "sampler.yaml").write_text(
        HAND_EDITED.replace("cfg: 8", "cfg: &c 8").replace("denoise: 1.0", "denoise: *c")
    )
    (project / "surfaces" / "misc.yaml").write_text("'9':\n  filename_prefix: comfy\n")
    commit_parent(project)
    prefix = SetControl(node_id="9", key="filename_prefix", value="tint")

    with candidate_checkout(
        project, recorded_source(), scope=scope("3", "9"), edits=[prefix, CFG_7]
    ) as made:
        assert made.objections
        assert made.diff == ""


# Changes already in the checkout


def edit_steps(text: str) -> Callable[[Path], None]:
    def edit(checkout: Path) -> None:
        path = checkout / "surfaces" / "sampler.yaml"
        path.write_text(path.read_text().replace("steps: 20", f"steps: {text}"))

    return edit


def test_a_request_to_restore_the_committed_value_replaces_the_uncommitted_one(
    project: Path,
) -> None:
    restore = SetControl(node_id="3", key="steps", value=20)

    with candidate_checkout(
        project, recorded_source(), edit_steps("21"), scope=scope("3"), edits=[restore]
    ) as made:
        assert made.diff == ""
        assert load_yaml(made.checkout / "surfaces" / "sampler.yaml")["3"]["steps"] == 20
        assert made.candidate.ready


def test_a_request_that_agrees_with_a_pin_leaves_the_editable_value_alone_outside_the_scope(
    project: Path,
) -> None:
    write_goal(project, pinned_inputs=[{"node_id": "3", "key": "cfg", "value": 7}])
    commit_parent(project)

    with candidate_checkout(project, recorded_source(), scope=scope(), edits=[CFG_7]) as made:
        assert made.candidate.ready
        assert made.candidate.difference.controls == ()
        assert made.diff == ""
        assert load_yaml(made.checkout / "surfaces" / "sampler.yaml")["3"]["cfg"] == 8

    conflicting = SetControl(node_id="3", key="cfg", value=8)
    with candidate_checkout(
        project, recorded_source(), scope=scope("3"), edits=[conflicting]
    ) as made:
        assert made.objections
        assert made.diff == ""


def test_an_unrequested_change_already_in_the_checkout_is_not_rewritten(project: Path) -> None:
    before = edit_steps("+21")

    for edits in ([], [CFG_7]):
        with candidate_checkout(
            project, recorded_source(), before, scope=scope("3"), edits=edits
        ) as made:
            assert "steps: +21" in (made.checkout / "surfaces" / "sampler.yaml").read_text()
            assert sorted(changed_lines(made.diff)) == sorted(
                ["-  steps: 20", "+  steps: +21", *(["-  cfg: 8", "+  cfg: 7"] if edits else [])]
            )
