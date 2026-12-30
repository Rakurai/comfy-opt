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


def test_failed_patch_leaves_candidate_unchanged(tmp_path: Path) -> None:
    candidate = tmp_path / "graph.json"
    candidate.write_text(json.dumps(GRAPH))
    ctx = Context({}, [], [], {}, None, asyncio.Event())
    edits = [
        {"op": "replace", "path": "/3/inputs/steps", "value": 30},
        {"op": "replace", "path": "/3/inputs/missing", "value": 1},
    ]
    result = asyncio.run(ComfyOpt().apply_edits(ctx, candidate, edits))
    assert [d.details["edit"] for d in result] == [1]
    assert json.loads(candidate.read_text()) == GRAPH
    bad_pointer = [{"op": "add", "path": "/3/inputs/steps/x", "value": 1}]
    assert asyncio.run(ComfyOpt().apply_edits(ctx, candidate, bad_pointer))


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
