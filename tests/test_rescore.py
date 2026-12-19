"""E19: `comfy-opt rescore <target> <source-run-dir>` scores a run's retained images again.

A source run is written by `clo evaluate` against a scripted ComfyUI. The goal is then changed and
the command scores the retained images under it, with ComfyUI unreachable and a fake analyst
behind httpx's mock transport. Expected scores and aggregates are worked out by hand from the
fake's scripted answers and the goal's weights.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.run_files import validate_run_id
from comfy_opt.core.run_record import ResultsManifest
from tests.support.analyst_endpoint import ANALYST_KEY_ENV as LOCAL_KEY_ENV
from tests.support.analyst_endpoint import (
    FakeAnalystEndpoint,
    configure_analyst,
)
from tests.support.checks import (
    add_image_loader,
    fresh_target,
    place_image,
    write_bindings,
    write_goal,
)
from tests.support.goals import axis
from tests.support.pending import SETTLED_PARTIAL
from tests.support.rescore import (
    edit_manifest,
    manifest_of,
    outputs_of,
    partial_source,
    refused,
    render,
    rescore,
    run_names,
    slots_of,
    succeeded,
    tree,
    two_images,
)
from tests.support.standalone import set_platform_config

pytestmark = pytest.mark.usefixtures("isolated_git")

REFERENCE = {
    "slot": "ref",
    "node_id": "10",
    "image": "input/ref.png",
    "sha256": "c" * 64,
    "uploaded_as": "comfy-opt-cccc.png",
}


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", LOCAL_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    target = fresh_target(tmp_path)
    write_goal(
        target,
        axes=[axis("adherence", 3), axis("realism", 1)],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )
    return target


def change_goal(target: Path) -> None:
    """The operator's edit: `realism` becomes `composition` and the weights are equal."""
    write_goal(
        target,
        axes=[axis("adherence", 1), axis("composition", 1)],
        required_elements=["apple"],
        forbidden_elements=["text"],
    )


def current_goal_endpoint() -> FakeAnalystEndpoint:
    """Scores the changed goal's axes and finds neither element in the image."""
    return FakeAnalystEndpoint(
        scores={"adherence": 0.6, "composition": 0.2},
        detections={"apple": "absent", "text": "absent"},
    )


# Claiming the new run


def test_rescore_claims_a_new_run_under_the_output_root_and_leaves_the_source_untouched(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    before = tree(source)
    change_goal(target)

    payload = succeeded(rescore(target, source, monkeypatch, run_id="rescored-1"))

    claimed = target / "output" / "evaluations" / "rescored-1"
    assert payload["run_id"] == "rescored-1"
    assert Path(payload["run_dir"]).resolve() == claimed.resolve()
    assert run_names(target) == ["render-1", "rescored-1"]
    assert manifest_of(claimed)["run_id"] == "rescored-1"
    assert tree(source) == before


def test_a_fresh_id_is_minted_when_no_run_id_is_supplied(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)

    payload = succeeded(rescore(target, source, monkeypatch))

    assert validate_run_id(payload["run_id"]) == payload["run_id"]
    assert payload["run_id"] != "render-1"
    assert run_names(target) == sorted(["render-1", payload["run_id"]])


def test_reusing_an_existing_run_id_is_refused_and_that_run_is_preserved(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    before = tree(source)
    change_goal(target)
    endpoint = current_goal_endpoint()

    result = rescore(target, source, monkeypatch, run_id="render-1", endpoint=endpoint)

    refused(result, "run_id_reused")
    assert tree(source) == before
    assert endpoint.requests == []
    assert run_names(target) == ["render-1"]


def test_the_new_run_goes_under_the_configured_output_root(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    change_goal(target)
    configure_analyst(target, monkeypatch, current_goal_endpoint(), output_root="scores")

    payload = succeeded(rescore(target, source, monkeypatch, run_id="rescored-1"))

    assert run_names(target, "scores") == ["rescored-1"]
    assert run_names(target) == ["render-1"]
    assert payload["evidence_ref"] == "evaluations/rescored-1"


# Provenance: what is copied and what is kept


def test_decoded_outputs_are_copied_at_their_retained_paths_with_their_original_identity(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    edit_manifest(source, lambda m: m.update(references=[REFERENCE]))
    old = manifest_of(source)
    change_goal(target)

    payload = succeeded(
        rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=current_goal_endpoint())
    )

    new_dir = target / "output" / "evaluations" / "rescored-1"
    new = manifest_of(new_dir)
    ResultsManifest.model_validate(new)
    old_outputs = outputs_of(old)
    assert len(old_outputs) == 4
    for before, after in zip(old_outputs, outputs_of(new), strict=True):
        assert after["identity"] == before["identity"]
        assert after["identity"]["run_id"] == "render-1"
        assert (after["file"], after["sha256"]) == (before["file"], before["sha256"])
        assert (new_dir / after["file"]).read_bytes() == (source / before["file"]).read_bytes()
    assert tree(new_dir / "outputs") == tree(source / "outputs")
    assert [r["seeds"] for r in new["replicas"]] == [r["seeds"] for r in old["replicas"]]
    assert all(r["seeds"] for r in new["replicas"])
    assert [r["graph_sha256"] for r in new["replicas"]] == [
        r["graph_sha256"] for r in old["replicas"]
    ]
    assert old["graph_sha256"] is not None
    assert new["source_run"] == {
        "run_id": "render-1",
        "path": "evaluations/render-1",
        "graph_sha256": old["graph_sha256"],
    }
    assert payload["source_run"] == new["source_run"]
    assert new["references"] == [REFERENCE]
    assert (new["seed_strategy"], new["seed_detection"]) == (
        old["seed_strategy"],
        old["seed_detection"],
    )
    assert new["run_id"] == "rescored-1"


def test_a_source_outside_the_output_root_is_recorded_by_its_absolute_path(
    target: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = render(target, monkeypatch)
    elsewhere = tmp_path / "elsewhere" / "kept-run"
    elsewhere.parent.mkdir()
    source.rename(elsewhere)

    payload = succeeded(rescore(target, elsewhere, monkeypatch, run_id="rescored-1"))

    recorded = Path(payload["source_run"]["path"])
    assert recorded.is_absolute()
    assert recorded.resolve() == elsewhere.resolve()
    assert payload["source_run"]["run_id"] == "render-1"


# Scoring under the current goal


def test_the_retained_images_are_scored_under_the_current_goal_once_per_dedupe_group(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    change_goal(target)
    endpoint = current_goal_endpoint()

    payload = succeeded(
        rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=endpoint)
    )

    new_dir = target / "output" / "evaluations" / "rescored-1"
    new = manifest_of(new_dir)
    assert len(endpoint.requests) == 2
    assert "composition" in endpoint.user_text() and "realism" not in endpoint.user_text()
    expected = {
        "adherence": 0.6,
        "composition": 0.2,
        "weighted_blend": 0.4,
        "weighted_blend_std": 0.0,
    }
    assert new["aggregates"] == pytest.approx(expected)
    assert payload["aggregate_metrics"] == pytest.approx(expected)
    for output in outputs_of(new):
        assert output["status"] == "scored"
        assert output["scores"] == {"adherence": 0.6, "composition": 0.2}
        assert output["detections"] == {"apple": "absent", "text": "absent"}
        assert output["metrics"] is not None
    assert {o["dedupe_group"] for o in outputs_of(new)} == {0, 1}
    assert new["evaluator"]["components"]["analyst"] == "chat-vision"
    assert new["state"] == payload["state"] == "complete"


def test_output_checks_are_judged_again_and_mapped_into_the_result(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    change_goal(target)

    payload = succeeded(
        rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=current_goal_endpoint())
    )

    new = manifest_of(target / "output" / "evaluations" / "rescored-1")
    for output in outputs_of(new):
        assert output["checks"] == [
            {"name": "required.apple", "status": "failed", "reason": None},
            {"name": "forbidden.text", "status": "passed", "reason": None},
        ]
    assert new["checks"] == {
        "required.apple": {"status": "failed", "passed": 0, "failed": 4, "unverified": 0},
        "forbidden.text": {"status": "passed", "passed": 4, "failed": 0, "unverified": 0},
    }
    assert payload["constraints"] == {"required.apple": "failed", "forbidden.text": "passed"}
    assert payload["evidence_ref"] == "evaluations/rescored-1"
    assert payload["evaluator_version"] == "pipeline-1"
    assert payload["replica_count"] == {"scored": 4, "decoded": 4, "total": 4}
    assert payload["failure"] is None


def test_a_run_whose_analyst_was_down_is_scored_by_a_later_rescore(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    down = FakeAnalystEndpoint(replies=["unreachable"] * 6)
    source = render(target, monkeypatch, endpoint=down, fails=True)
    assert manifest_of(source)["state"] == "failed"
    before = tree(source)

    payload = succeeded(
        rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=FakeAnalystEndpoint())
    )

    new = manifest_of(target / "output" / "evaluations" / "rescored-1")
    assert payload["state"] == new["state"] == "complete"
    assert {o["status"] for o in outputs_of(new)} == {"scored"}
    assert new["failure"] is None
    assert tree(source) == before


def test_an_analyst_that_gives_up_leaves_a_failed_new_run_and_the_result_says_so(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    down = FakeAnalystEndpoint(replies=["unreachable"] * 6)

    payload = succeeded(rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=down))

    new = manifest_of(target / "output" / "evaluations" / "rescored-1")
    assert payload["state"] == new["state"] == "failed"
    assert payload["failure"]["code"] == "evaluator_failed"
    assert {o["status"] for o in outputs_of(new)} == {"evaluator_failed_with_image"}
    assert payload["aggregate_metrics"] == {}


# Partial evidence and older runs


@SETTLED_PARTIAL
def test_expected_slots_survive_a_partial_source_and_only_decoded_images_are_scored(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch, partial_source(target))
    old = manifest_of(source)
    endpoint = FakeAnalystEndpoint(detections={"text": "absent"})

    result = rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=endpoint)

    payload = succeeded(result)
    new = manifest_of(target / "output" / "evaluations" / "rescored-1")
    kept, before = slots_of(new), slots_of(old)
    assert set(kept) == set(before)
    assert len(kept) == 12
    for key, output in kept.items():
        replica, node_id, _ = key
        decoded_in_source = before[key]["decoded"]
        assert decoded_in_source == (node_id == "9" and replica != 1)
        if decoded_in_source:
            assert output["status"] == "scored"
            assert output["file"] == before[key]["file"]
        else:
            assert output["status"] == "missing"
            assert (output["file"], output["sha256"], output["decoded"]) == (None, None, False)
            assert output["missing_evidence"] == [{"kind": "replica_failed", "target": None}]
            assert {c["status"] for c in output["checks"]} == {"unverified"}
    assert [r["failure"] for r in new["replicas"]] == [r["failure"] for r in old["replicas"]]
    assert new["replicas"][1]["failure"] == {"phase": "runtime", "code": "RuntimeError"}
    assert new["missing_evidence"]["replica_failed"] == 9
    assert new["checks"]["required.apple"] == {
        "status": "unverified",
        "passed": 3,
        "failed": 0,
        "unverified": 9,
    }
    assert set(payload["constraints"].values()) == {"unverified"}
    assert payload["replica_count"] == {"scored": 3, "decoded": 3, "total": 4}
    assert len(endpoint.requests) == 1
    assert not list((target / "output/evaluations/rescored-1/outputs").glob("*/20-0/*"))


# What the command needs and what it refuses


def test_rescore_needs_the_analyst_endpoint_and_claims_nothing_without_it(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = render(target, monkeypatch)
    before = tree(source)
    set_platform_config(target)

    result = rescore(target, source, monkeypatch, run_id="rescored-1")

    refused(result, "analyst_not_configured")
    assert run_names(target) == ["render-1"]
    assert tree(source) == before


@pytest.mark.parametrize("key", [None, ""], ids=["unset", "empty"])
def test_an_unset_or_empty_analyst_key_refuses_the_command_naming_only_the_variable(
    target: Path, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    source = render(target, monkeypatch)
    endpoint = current_goal_endpoint()
    if key is None:
        monkeypatch.delenv(LOCAL_KEY_ENV)
    else:
        monkeypatch.setenv(LOCAL_KEY_ENV, key)

    result = rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=endpoint)

    error = refused(result, "endpoint_key_missing")
    assert error["details"]["variable"] == LOCAL_KEY_ENV
    assert endpoint.requests == []
    assert run_names(target) == ["render-1"]


@pytest.mark.parametrize(
    ("damage", "code"),
    [
        ("not_a_target", "not_an_experiment_target"),
        ("no_goal", "goal_not_found"),
        ("reserved_axis", "invalid_goal"),
    ],
)
def test_a_target_that_cannot_be_scored_is_refused_before_anything_is_claimed(
    target: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, damage: str, code: str
) -> None:
    source = render(target, monkeypatch)
    endpoint = current_goal_endpoint()
    scored = target
    if damage == "not_a_target":
        scored = tmp_path / "not-a-target"
        scored.mkdir()
    elif damage == "no_goal":
        (target / "goal.yaml").unlink()
    else:
        write_goal(target, axes=[axis("weighted_blend", 1)])

    result = rescore(scored, source, monkeypatch, run_id="rescored-1", endpoint=endpoint)

    refused(result, code)
    assert endpoint.requests == []
    assert run_names(target) == ["render-1"]


def test_a_goal_with_a_pin_and_a_reference_renders_offline_and_is_rescored_with_the_same_inputs(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_image_loader(target, "10")
    write_goal(
        target,
        axes=[axis("adherence", 1)],
        pinned_inputs=[{"node_id": "3", "key": "cfg", "value": 9}],
        input_slots=[{"name": "reference", "node_id": "10"}],
    )
    write_bindings(target, ("reference", "input/ref.png", "what the image is"))
    place_image(target, "input/ref.png")
    source = two_images()
    rendered = render(target, monkeypatch, source)

    payload = succeeded(rescore(target, rendered, monkeypatch, run_id="rescored-1"))

    uploaded = {graph["10"]["inputs"]["image"] for graph in source.submitted}
    assert len(uploaded) == 1 and all(g["3"]["inputs"]["cfg"] == 9 for g in source.submitted)
    first = manifest_of(rendered)["references"]
    second = manifest_of(target / "output" / "evaluations" / "rescored-1")["references"]
    assert [r["slot"] for r in first] == ["reference"]
    assert second == first
    assert payload["state"] == "complete"


def test_a_manifest_path_outside_the_run_directory_is_refused_before_anything_is_claimed(
    target: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = render(target, monkeypatch)
    outside = tmp_path / "elsewhere.png"
    outside.write_bytes(next((source / "outputs").rglob("*.png")).read_bytes())

    def point_outside(manifest: dict[str, Any]) -> None:
        output = outputs_of(manifest)[0]
        output["file"] = str(outside)

    edit_manifest(source, point_outside)

    refused(rescore(target, source, monkeypatch, run_id="rescored-1"), "source_run_unreadable")
    assert run_names(target) == ["render-1"]
