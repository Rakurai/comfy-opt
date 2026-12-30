"""Control documents must match the graph without discarding locked or requested choices."""

import asyncio
import json
from pathlib import Path
from typing import Any

from loam.adapter import Basis, Context

from comfy_opt.adapter import ComfyOpt

SEED = "/3/inputs/seed"
GRAPH = {
    "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20}},
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512}},
}


def run(
    tmp_path: Path,
    graph: dict[str, Any],
    controls: dict[str, Any],
    *,
    basis: tuple[dict[str, Any], dict[str, Any]] | None = None,
    kind: str = "instruction",
    requested: dict[str, Any] | None = None,
) -> list[tuple[str, str]]:
    """Validate offline (stop is set, so ComfyUI is never contacted)."""
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps(graph))
    given = None
    if basis:
        parent = tmp_path / "parent.json"
        parent.write_text(json.dumps(basis[0]))
        given = Basis(parent, basis[1])
    stop = asyncio.Event()
    stop.set()
    ctx = Context({}, [], [], {}, None, stop, source_kind=kind, requested_controls=requested or {})
    result = asyncio.run(ComfyOpt().validate(ctx, candidate, given, controls))
    return [(d.category, d.message) for d in result.diagnostics if d.category == "candidate"]


def seed(policy: str = "random", start: int = 5) -> dict[str, Any]:
    return {"randomness": [{"path": SEED, "policy": policy, "start": start}]}


def test_arbitrary_integer_cannot_be_randomness(tmp_path: Path) -> None:
    """Varying a width would silently change the experiment rather than the draw."""
    controls = {"randomness": [{"path": "/5/inputs/width", "policy": "random", "start": 512}]}
    problems = run(tmp_path, GRAPH, controls | {"frozen": [SEED]})
    assert any("/5/inputs/width" in m and "randomness" in m for _, m in problems)


def test_integers_in_the_graph_are_not_demanded_as_sources(tmp_path: Path) -> None:
    """False-positive guard: width, height and steps need no control entries."""
    assert run(tmp_path, GRAPH, seed()) == []


def test_inherited_freeze_cannot_be_dropped_or_changed(tmp_path: Path) -> None:
    parent_controls = {"frozen": [SEED], "randomness": []}
    edited = json.loads(json.dumps(GRAPH))
    edited["3"]["inputs"]["seed"] = 9
    dropped = run(tmp_path, GRAPH, {}, basis=(GRAPH, parent_controls))
    changed = run(tmp_path, edited, {}, basis=(GRAPH, parent_controls))
    kept = run(tmp_path, GRAPH, {"frozen": [SEED]}, basis=(GRAPH, parent_controls))
    assert any("inherited frozen" in m for _, m in dropped)
    assert any("changed from 5 to 9" in m for _, m in changed)
    assert kept == []


def test_requested_freeze_cannot_be_dropped(tmp_path: Path) -> None:
    requested = {"frozen": [SEED], "randomness": [{"path": SEED, "policy": "fixed", "start": 5}]}
    problems = run(tmp_path, GRAPH, {}, requested=requested)
    assert any("requested frozen" in m for _, m in problems)
    assert run(tmp_path, GRAPH, requested, requested=requested) == []


def test_delegated_builder_keeps_requested_policy(tmp_path: Path) -> None:
    requested = seed("increment", 5)
    changed = run(tmp_path, GRAPH, seed("random", 5), requested=requested)
    omitted = run(tmp_path, GRAPH, {"frozen": [SEED]}, requested=requested)
    assert any("Requested policy" in m for _, m in changed)
    assert any("Requested source" in m for _, m in omitted)
    assert run(tmp_path, GRAPH, requested, requested=requested) == []
    # The same controls are free choices when the operator did not request them.
    assert run(tmp_path, GRAPH, seed("random", 5), kind="edits", requested=requested) == []


def test_builder_added_source_needs_controls_update(tmp_path: Path) -> None:
    added = GRAPH | {"9": {"class_type": "KSampler", "inputs": {"seed": 77}}}
    problems = run(tmp_path, added, seed(), basis=(GRAPH, seed()))
    assert any("/9/inputs/seed" in m and "added" in m for _, m in problems)
    covered = seed() | {"frozen": ["/9/inputs/seed"]}
    assert run(tmp_path, added, covered, basis=(GRAPH, seed())) == []


def test_seed_edit_must_agree_with_chosen_start(tmp_path: Path) -> None:
    edited = json.loads(json.dumps(GRAPH))
    edited["3"]["inputs"]["seed"] = 8
    basis = (GRAPH, seed())
    assert run(tmp_path, edited, seed(start=8), basis=basis, kind="edits") == []
    bad = run(tmp_path, edited, seed(start=6), basis=basis, kind="edits")
    assert any("disagrees" in m for _, m in bad)


def apply(
    tmp_path: Path,
    edits: list[dict[str, Any]],
    controls: dict[str, Any],
    changes: dict[str, Any] | None,
    *,
    graph: dict[str, Any] = GRAPH,
    requested: dict[str, Any] | None = None,
    inputs: dict[str, Any] | None = None,
    parent: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Returns (controls, objections, the candidate file afterwards). parent is its controls."""
    candidate = tmp_path / "graph.json"
    candidate.write_text(json.dumps(graph))
    ctx = Context(
        {},
        [],
        [],
        {},
        None,
        asyncio.Event(),
        requested_controls=requested or {},
        source_kind="instruction" if changes is not None else "edits",
        inputs=inputs or {},
    )
    basis = None
    if parent is not None:
        artifact = tmp_path / "parent.json"
        artifact.write_text(json.dumps(GRAPH))
        basis = Basis(artifact, parent)
    result, diags = asyncio.run(
        ComfyOpt().apply_edits(ctx, candidate, edits, controls, changes, basis)
    )
    return result, [d.message for d in diags], json.loads(candidate.read_text())


STEPS = [{"op": "replace", "path": "/3/inputs/steps", "value": 30}]
SECOND = [{"op": "add", "path": "/9", "value": {"class_type": "KSampler", "inputs": {"seed": 77}}}]


def test_failed_patch_leaves_candidate_and_controls_unchanged(tmp_path: Path) -> None:
    edits = [*STEPS, {"op": "replace", "path": "/3/inputs/missing", "value": 1}]
    modes: list[dict[str, Any] | None] = [None, {}]
    for changes in modes:
        controls, problems, written = apply(tmp_path, edits, seed(), changes)
        assert controls == seed()
        assert len(problems) == 1 and "Edit 1" in problems[0]
        assert written == GRAPH


def test_exact_edits_do_not_reconcile_controls(tmp_path: Path) -> None:
    """The caller's controls stay as supplied. A new sampler is validation's concern."""
    controls, problems, written = apply(tmp_path, SECOND, seed(), None)
    assert (controls, problems) == (seed(), [])
    assert "9" in written
    gone = [{"op": "remove", "path": "/3"}]
    _, problems, written = apply(tmp_path, gone, seed(), None)
    assert any("/3/inputs/seed" in m for m in problems)
    assert written == GRAPH
    _, problems, _ = apply(tmp_path, [], seed(), None)
    assert problems


def test_builder_with_no_changes_may_submit_no_operations(tmp_path: Path) -> None:
    controls, problems, written = apply(tmp_path, [], seed("increment"), {})
    assert problems == []
    assert controls["randomness"] == seed("increment")["randomness"]
    assert written == GRAPH


def test_added_sampler_gets_fixed_seed_or_the_requested_policy_in_one_submission(
    tmp_path: Path,
) -> None:
    default, problems, _ = apply(tmp_path, SECOND, seed("increment"), {})
    assert problems == []
    assert default["randomness"] == [
        {"path": SEED, "policy": "increment", "start": 5},
        {"path": "/9/inputs/seed", "policy": "fixed", "start": 77},
    ]
    chosen = {"randomness": [{"path": "/9/inputs/seed", "policy": "random"}]}
    result, problems, _ = apply(tmp_path, SECOND, seed("increment"), chosen)
    assert problems == []
    assert result["randomness"][1] == {"path": "/9/inputs/seed", "policy": "random", "start": 77}


def test_removed_sampler_drops_its_entry_and_an_edited_seed_becomes_its_start(
    tmp_path: Path,
) -> None:
    two = GRAPH | {"9": {"class_type": "KSampler", "inputs": {"seed": 77}}}
    controls = seed() | {"randomness": [*seed()["randomness"], *seed("fixed", 77)["randomness"]]}
    controls["randomness"][1]["path"] = "/9/inputs/seed"
    result, problems, _ = apply(tmp_path, [{"op": "remove", "path": "/9"}], controls, {}, graph=two)
    assert problems == []
    assert [r["path"] for r in result["randomness"]] == [SEED]
    edit = [{"op": "replace", "path": "/3/inputs/seed", "value": 8}]
    result, problems, _ = apply(tmp_path, edit, seed("increment"), {})
    assert problems == []
    assert result["randomness"] == [{"path": SEED, "policy": "increment", "start": 8}]


def test_requested_choices_survive_and_conflicting_changes_are_refused(tmp_path: Path) -> None:
    requested = seed("increment", 5)
    result, problems, _ = apply(tmp_path, STEPS, {}, {}, requested=requested)
    assert problems == []
    assert result["randomness"] == requested["randomness"]
    before = seed("increment", 5)
    clash = {"randomness": [{"path": SEED, "policy": "random"}]}
    result, problems, written = apply(tmp_path, STEPS, before, clash, requested=requested)
    assert any("Requested policy" in m for m in problems)
    assert result == before
    assert written == GRAPH


def test_frozen_inputs_cannot_be_edited_or_varied(tmp_path: Path) -> None:
    locked = {"frozen": [SEED], "randomness": [{"path": SEED, "policy": "fixed", "start": 5}]}
    edit = [{"op": "replace", "path": "/3/inputs/seed", "value": 9}]
    _, problems, written = apply(tmp_path, edit, locked, {})
    assert any("changed from 5 to 9" in m for m in problems)
    assert written == GRAPH
    vary = {"randomness": [{"path": SEED, "policy": "random"}]}
    _, problems, _ = apply(tmp_path, STEPS, locked, vary)
    assert any("cannot vary independently" in m for m in problems)
    result, problems, _ = apply(tmp_path, STEPS, locked, {"frozen": ["/5/inputs/width"]})
    assert problems == []
    assert result["frozen"] == [SEED, "/5/inputs/width"]


def test_sources_are_named_by_path_and_must_be_seeds(tmp_path: Path) -> None:
    for path in ("/5/inputs/width", "/2/inputs/seed"):
        changes = {"randomness": [{"path": path, "policy": "random"}]}
        _, problems, _ = apply(tmp_path, STEPS, seed(), changes)
        assert any(path in m and "seed input" in m for m in problems)


def test_unresolved_seed_link_is_refused(tmp_path: Path) -> None:
    link = [{"op": "replace", "path": "/3/inputs/seed", "value": ["5", 0]}]
    controls, problems, written = apply(tmp_path, link, seed(), {})
    assert any("/3/inputs/seed" in m for m in problems)
    assert controls == seed()
    assert written == GRAPH


def test_loaders_are_bound_by_node_and_inherited_bindings_are_kept(tmp_path: Path) -> None:
    loader = {"class_type": "LoadImage", "inputs": {"image": "a.png"}}
    add = [{"op": "add", "path": "/7", "value": loader}]
    inputs = {"pose": tmp_path / "pose.png"}
    inputs["pose"].write_bytes(b"x")
    result, problems, _ = apply(tmp_path, add, seed(), {"images": {"7": "pose"}}, inputs=inputs)
    assert problems == []
    assert result["images"] == {"7": "pose"}
    graph = GRAPH | {"7": loader}
    keep = seed() | {"images": {"7": "pose"}}
    result, problems, _ = apply(tmp_path, STEPS, keep, {}, graph=graph, inputs=inputs)
    assert (problems, result["images"]) == ([], {"7": "pose"})
    rebind = {"images": {"7": "other"}}
    _, problems, _ = apply(tmp_path, STEPS, keep, rebind, graph=graph, inputs=inputs | {"other": 1})
    assert any("Keep image loader 7" in m for m in problems)
    result, problems, _ = apply(tmp_path, [{"op": "remove", "path": "/7"}], keep, {}, graph=graph)
    assert (problems, result["images"]) == ([], {})
    _, problems, _ = apply(tmp_path, STEPS, seed(), {"images": {"5": "pose"}}, inputs=inputs)
    assert any("not a LoadImage" in m for m in problems)
    _, problems, _ = apply(tmp_path, add, seed(), {"images": {"7": "unknown"}}, inputs=inputs)
    assert any("binding unknown" in m for m in problems)


def test_review_requires_each_image_binding_input() -> None:
    review = {"images": {"7": "subject"}, "randomness": [], "frozen": []}
    request: dict[str, Any] = {"review_controls": review, "controls": review, "inputs": {}}
    fields = [o["field"] for o in ComfyOpt.check_request("change", request, {})]
    assert fields == ["inputs.subject"]
    request["inputs"] = {"subject": "/tmp/a.png"}
    assert ComfyOpt.check_request("change", request, {}) == []


def test_objections_use_dotted_indices() -> None:
    request: dict[str, Any] = {
        "source": {"edits": [{"op": "replace", "path": "/1"}]},
        "controls": {"randomness": [{"path": "bad", "policy": "x", "start": -1}]},
    }
    fields = {o["field"] for o in ComfyOpt.check_request("change", request, {})}
    assert "source.edits.0.value" in fields
    assert not any("[" in f for f in fields)


def test_linked_unknown_seed_cannot_be_approved_with_empty_controls(tmp_path: Path) -> None:
    unknown = {
        "1": {"class_type": "Unrecognized", "inputs": {}},
        "2": {"class_type": "KSampler", "inputs": {"seed": ["1", 0]}},
    }
    assert any("/2/inputs/seed" in text for _, text in run(tmp_path, unknown, {}))


def test_explicit_missing_resource_is_a_dependency_but_a_guess_can_be_corrected() -> None:
    from comfy_opt.validate import resources

    ctx = Context({}, [], [], {}, None, asyncio.Event(), source_kind="instruction")
    graph = {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": "requested.safetensors"},
        },
        "2": {"class_type": "UnknownNode", "inputs": {}},
    }
    info = {
        "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["other.safetensors"]]}}}
    }
    ctx.instruction = "Use requested.safetensors and UnknownNode."
    assert [d.category for d in resources(ctx, graph, info, None, set())] == [
        "dependency",
        "dependency",
    ]
    ctx.instruction = "Use other-requested.safetensors and UnknownNodeV2"
    assert [d.category for d in resources(ctx, graph, info, None, set())] == [
        "candidate",
        "candidate",
    ]


def test_inherited_policy_expires_with_node_but_override_and_freeze_do_not(tmp_path: Path) -> None:
    controls = seed()
    remove = [{"op": "remove", "path": "/3"}]
    result, issues, after = apply(tmp_path, remove, controls, {}, requested=controls)
    assert not issues and not result["randomness"]
    result, issues, after = apply(tmp_path, [], result, {}, graph=after, requested=controls)
    assert not issues
    basis = GRAPH, controls
    assert not run(tmp_path, after, result, basis=basis, requested=controls)
    assert run(tmp_path, after, result, basis=basis, requested=seed("increment"))
    _, issues, unchanged = apply(tmp_path, remove, controls, {}, requested={"frozen": [SEED]})
    assert issues and unchanged == GRAPH


RETUNE = {"randomness": [{"path": SEED, "policy": "random"}]}
RESEED = [{"op": "replace", "path": "/3/inputs/seed", "value": 9}]


def test_inherited_policy_can_be_changed_by_delegated_edits_but_not_without_a_basis(
    tmp_path: Path,
) -> None:
    inherited = seed("fixed", 5)
    result, problems, _ = apply(
        tmp_path, STEPS, inherited, RETUNE, requested=inherited, parent=inherited
    )
    assert problems == []
    assert result["randomness"] == [{"path": SEED, "policy": "random", "start": 5}]
    _, problems, written = apply(tmp_path, STEPS, inherited, RETUNE, requested=inherited)
    assert any("Requested policy" in m for m in problems)
    assert written == GRAPH


def test_inherited_seed_value_can_be_edited_and_becomes_the_start(tmp_path: Path) -> None:
    inherited = seed("fixed", 5)
    result, problems, written = apply(
        tmp_path, RESEED, inherited, {}, requested=inherited, parent=inherited
    )
    assert problems == []
    assert result["randomness"] == [{"path": SEED, "policy": "fixed", "start": 9}]
    assert written["3"]["inputs"]["seed"] == 9
    _, problems, _ = apply(tmp_path, RESEED, inherited, {}, requested=inherited)
    assert any("start" in m for m in problems)


def test_explicit_request_differing_from_the_parent_is_still_kept(tmp_path: Path) -> None:
    parent = seed("fixed", 5)
    asked = seed("increment", 5)
    _, problems, written = apply(tmp_path, STEPS, parent, RETUNE, requested=asked, parent=parent)
    assert any("Requested policy" in m for m in problems)
    assert written == GRAPH
    result, problems, _ = apply(tmp_path, STEPS, parent, {}, requested=asked, parent=parent)
    assert problems == []
    assert result["randomness"] == asked["randomness"]


def test_new_requested_row_absent_from_the_parent_is_explicit(tmp_path: Path) -> None:
    asked = seed("increment", 5)
    clash = apply(tmp_path, STEPS, {}, RETUNE, requested=asked, parent={})
    assert any("Requested policy" in m for m in clash[1])


def test_requested_freeze_stays_binding_with_a_basis(tmp_path: Path) -> None:
    inherited = seed("fixed", 5)
    requested = inherited | {"frozen": [SEED]}
    _, problems, written = apply(
        tmp_path, RESEED, inherited, {}, requested=requested, parent=inherited
    )
    assert any("Frozen" in m for m in problems)
    assert written == GRAPH
    result, problems, _ = apply(
        tmp_path, STEPS, inherited, {}, requested=requested, parent=inherited
    )
    assert problems == []
    assert result["frozen"] == [SEED]


def test_inherited_freeze_in_the_parent_cannot_be_dropped_by_delegated_edits(
    tmp_path: Path,
) -> None:
    parent = seed("fixed", 5) | {"frozen": [SEED]}
    result, problems, _ = apply(
        tmp_path, STEPS, seed("fixed", 5), {}, requested=seed("fixed", 5), parent=parent
    )
    assert problems == []
    assert result["frozen"] == [SEED]


def test_validation_accepts_changes_to_an_inherited_row_but_not_an_explicit_one(
    tmp_path: Path,
) -> None:
    parent = seed("fixed", 5)
    final = seed("random", 5)
    basis = (GRAPH, parent)
    assert run(tmp_path, GRAPH, final, basis=basis, requested=parent) == []
    assert run(tmp_path, GRAPH, final, requested=parent)
    explicit = run(tmp_path, GRAPH, final, basis=basis, requested=seed("increment", 5))
    assert any("must be kept" in m for _, m in explicit)


def test_validation_lets_an_inherited_row_be_removed_but_not_an_explicit_one(
    tmp_path: Path,
) -> None:
    parent = seed("fixed", 5)
    without = {"3": GRAPH["3"] | {"inputs": {"seed": 5}}, "5": GRAPH["5"]}
    del without["3"]
    basis = (GRAPH, parent)
    assert run(tmp_path, without, {}, basis=basis, requested=parent) == []
    gone = run(tmp_path, without, {}, basis=basis, requested=seed("increment", 5))
    assert any("Requested source" in m for _, m in gone)


def test_validation_keeps_requested_freezes_with_a_basis(tmp_path: Path) -> None:
    parent = seed("fixed", 5)
    requested = parent | {"frozen": [SEED]}
    problems = run(tmp_path, GRAPH, parent, basis=(GRAPH, parent), requested=requested)
    assert any("Keep requested frozen" in m for _, m in problems)
