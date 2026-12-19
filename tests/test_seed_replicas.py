"""E1 to E6 and the story's replica examples: `clo evaluate` renders N seed replicas.

Everything is driven through `clo evaluate` against a scripted facade, so the tests see what a
consumer sees: the graphs ComfyUI was sent, the manifest the run left and the result `clo`
printed. Replica 0 submits the workflow's stored seeds; expected derived seeds are read from the
submitted graphs, never recomputed, and pinned by the properties the specification gives them
(deterministic, distinct per replica, dependent only on the stored value and the replica index).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_file import graph_sha256
from tests.support.analyst_endpoint import configure_analyst
from tests.support.catalogs import catalog, node_spec, widget
from tests.support.checks import (
    add_node,
    drop_input,
    edit_workflow,
    fresh_target,
    set_platform_policy,
)
from tests.support.png import png_bytes
from tests.support.proposals import commit_parent, freeze, objections
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, evaluated, use
from tests.support.targets import commit_all

pytestmark = pytest.mark.usefixtures("isolated_git")

WORKFLOW_SEED = 156680208700286
SEED_MAX = 2**64 - 1


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    return fresh_target(tmp_path)


def state_of(target: Path) -> dict[str, Any]:
    """The `status.json` of the one run the target holds."""
    [run] = (target / "clo" / "output" / "evaluations").iterdir()
    status: dict[str, Any] = json.loads((run / "status.json").read_text())
    return status


def sampler_seeds(source: FakeRunSource) -> list[int]:
    return [graph["3"]["inputs"]["seed"] for graph in source.submitted]


def recorded_seeds(manifest: dict[str, Any]) -> list[dict[str, int]]:
    return [replica["seeds"] for replica in manifest["replicas"]]


def drop_sampler_seed(target: Path) -> None:
    drop_input(target, "3", "seed")


# E1, E5: how many replicas run


def test_four_seed_replicas_run_by_default_the_first_with_the_workflows_own_seed(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    seeds = sampler_seeds(source)
    assert len(seeds) == 4
    assert len(set(seeds)) == 4
    assert seeds[0] == WORKFLOW_SEED
    assert all(0 <= seed <= SEED_MAX for seed in seeds)
    assert recorded_seeds(manifest) == [{"3.seed": seed} for seed in seeds]
    assert [r["replica_index"] for r in manifest["replicas"]] == [0, 1, 2, 3]
    assert [r["graph_sha256"] for r in manifest["replicas"]] == [
        graph_sha256(graph) for graph in source.submitted
    ]
    assert len({r["graph_sha256"] for r in manifest["replicas"]}) == 4
    assert source.count("check_reachable") == 1


@pytest.mark.parametrize("count", [1, 2, 6])
def test_the_configured_replica_count_sets_how_many_are_submitted(
    target: Path, monkeypatch: pytest.MonkeyPatch, count: int
) -> None:
    set_platform_policy(target, seed_replicas=count)
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert len(source.submitted) == count
    assert len(manifest["replicas"]) == count
    assert len(set(sampler_seeds(source))) == count


# E3: which seeds a run uses


def test_evaluating_the_same_workflow_twice_reproduces_the_seeds(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = FakeRunSource(), FakeRunSource()
    use(monkeypatch, first)
    evaluated(target)
    use(monkeypatch, second)
    evaluated(target)

    assert sampler_seeds(first) == sampler_seeds(second)


def test_a_changed_prompt_keeps_the_seeds_and_an_edited_seed_changes_them(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before, edited_prompt, edited_seed = FakeRunSource(), FakeRunSource(), FakeRunSource()
    use(monkeypatch, before)
    evaluated(target)
    edit_workflow(target, lambda w: w["6"]["inputs"].update(text="a different prompt"))
    commit_all(target)
    use(monkeypatch, edited_prompt)
    evaluated(target)
    edit_workflow(target, lambda w: w["3"]["inputs"].update(seed=42))
    commit_all(target)
    use(monkeypatch, edited_seed)
    evaluated(target)

    assert edited_prompt.submitted[0]["6"]["inputs"]["text"] == "a different prompt"
    assert sampler_seeds(edited_prompt) == sampler_seeds(before)
    assert sampler_seeds(edited_seed)[0] == 42
    assert not set(sampler_seeds(edited_seed)) & set(sampler_seeds(before))


def test_replica_one_submits_the_stored_values_and_a_frozen_input_cannot_be_changed(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = json.loads((target / "workflow.json").read_text())
    source = FakeRunSource()
    use(monkeypatch, source)
    evaluated(target)
    freeze(target, ("3", "seed"))
    commit_parent(target)
    edit_workflow(target, lambda w: w["3"]["inputs"].update(seed=42))

    assert source.submitted[0] == stored
    for graph in source.submitted[1:]:
        assert graph["3"]["inputs"]["seed"] != stored["3"]["inputs"]["seed"]
        graph["3"]["inputs"]["seed"] = stored["3"]["inputs"]["seed"]
        assert graph == stored
    [objection] = objections(target)
    assert "seed" in objection and "frozen" in objection


def test_each_seed_input_replicates_from_its_own_stored_value(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_node(target, "11", "RandomNoise", {"noise_seed": 5})
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert len(source.submitted) == 4
    noise = [graph["11"]["inputs"]["noise_seed"] for graph in source.submitted]
    assert noise[0] == 5
    assert len(set(noise)) == 4
    assert sampler_seeds(source)[0] == WORKFLOW_SEED
    assert [s["11.noise_seed"] for s in recorded_seeds(manifest)] == noise


def test_a_workflow_with_no_seed_input_renders_one_replica(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drop_sampler_seed(target)
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert len(source.submitted) == 1
    assert recorded_seeds(manifest) == [{}]


# E2: how a seed input is found


CUSTOM_SEED = node_spec("RandomNoise", widget("noise_value", control_after_generate=True))


def test_an_integer_input_the_catalog_marks_control_after_generate_is_a_seed_input(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_node(target, "11", "RandomNoise", {"noise_value": 5, "strength": 5})
    source = FakeRunSource(catalog=catalog(CUSTOM_SEED, *FakeRunSource().catalog.nodes.values()))
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    varied = [graph["11"]["inputs"]["noise_value"] for graph in source.submitted]
    assert len(set(varied)) == 4
    assert {graph["11"]["inputs"]["strength"] for graph in source.submitted} == {5}
    assert sorted(manifest["replicas"][0]["seeds"]) == ["11.noise_value", "3.seed"]
    assert manifest["seed_detection"] == "catalog"
    [requested] = source.catalog_requests
    assert {"KSampler", "SaveImage", "RandomNoise"} <= requested


def test_a_catalog_that_cannot_be_read_falls_back_to_names_and_the_manifest_says_so(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_node(target, "11", "RandomNoise", {"noise_value": 5})
    unreadable = ComfyOptError("comfy_response_unrecognized", "the catalog answer was unreadable")
    source = FakeRunSource(
        catalog=catalog(CUSTOM_SEED, *FakeRunSource().catalog.nodes.values()),
        faults={"node_catalog": unreadable},
    )
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert len(source.submitted) == 4
    assert sorted(manifest["replicas"][0]["seeds"]) == ["3.seed"]
    assert {graph["11"]["inputs"]["noise_value"] for graph in source.submitted} == {5}
    assert manifest["seed_detection"] == "names_only"


# E5, E6: partial batches, run-level faults, dedupe groups


def test_one_replica_failing_at_runtime_leaves_a_comparable_run_with_three_scored(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = ExecutionError("3", "KSampler", "THE-RUNTIME-TEXT", "OutOfMemoryError")
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    source = FakeRunSource(outcomes=outcomes)
    use(monkeypatch, source)
    configure_analyst(target, monkeypatch)

    evaluation, manifest = evaluated(target)

    assert len(source.submitted) == 4
    assert (manifest["state"], manifest["failure"]) == ("complete", None)
    [first, second, third, fourth] = manifest["replicas"]
    assert [o["status"] for o in second["outputs"]] == ["missing"]
    assert second["failure"]["phase"] == "runtime"
    for replica in (first, third, fourth):
        assert [o["status"] for o in replica["outputs"]] == ["scored"]
        assert replica["failure"] is None
    instability = evaluation["details"]["instability"]
    assert (instability["scored"], instability["total"]) == (3, 4)
    assert "THE-RUNTIME-TEXT" not in json.dumps(evaluation["details"])
    assert "weighted_blend" in evaluation["aggregate_metrics"]


def test_every_replica_failing_at_runtime_fails_the_run_with_the_runtime_phase(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = ExecutionError("3", "KSampler", "boom", None)
    source = FakeRunSource(outcome=RunOutcome("prompt-1", "error", error))
    use(monkeypatch, source)

    result = evaluate(target)

    assert result.exit_code == 1
    assert json.loads(result.stderr)["code"] == "RUN_FAILED"
    assert len(source.submitted) == 4
    assert (state_of(target)["state"], state_of(target)["failure"]["phase"]) == (
        "failed",
        "runtime",
    )


def test_a_submission_rejected_part_way_is_a_run_level_failure_and_stops_the_run(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rejection = ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow")
    source = FakeRunSource(fault_at={"submit": (2, rejection)})
    use(monkeypatch, source)

    result = evaluate(target)

    assert result.exit_code == 1
    assert json.loads(result.stderr)["code"] == "RUN_FAILED"
    assert source.count("submit") == 2
    assert (state_of(target)["state"], state_of(target)["failure"]["phase"]) == (
        "failed",
        "submit",
    )


def test_identical_outputs_share_a_dedupe_group_and_every_output_carries_scores(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [{"9": (f"{name}.png",)} for name in ("a", "a", "b", "b")]
    files = {"a.png": png_bytes(colour=(10, 10, 10)), "b.png": png_bytes(colour=(240, 240, 240))}
    source = FakeRunSource(outputs_by_run=names, file_bytes=files)
    use(monkeypatch, source)
    endpoint = configure_analyst(target, monkeypatch)

    _, manifest = evaluated(target)

    outputs = [o for r in manifest["replicas"] for o in r["outputs"]]
    assert len(endpoint.requests) == 2
    assert [o["dedupe_group"] for o in outputs] == [0, 0, 1, 1]
    assert outputs[0]["sha256"] == outputs[1]["sha256"] != outputs[2]["sha256"]
    assert all(o["status"] == "scored" and o["scores"] is not None for o in outputs)
