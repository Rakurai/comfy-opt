"""E1 to E6 and the story's replica examples: `clo evaluate` renders N seed replicas.

Everything is driven through `clo evaluate` against a scripted facade, so the tests see what a
consumer sees: the graphs ComfyUI was sent, the manifest the run left and the result `clo`
printed. Expected seeds are read from the submitted graphs, never recomputed, and the draw is
pinned by the properties the specification gives it (deterministic, distinct per replica, and
dependent on the chain seed and the first commit), not by its formula.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.assembler import graph_sha256
from comfy_opt.core.errors import ComfyOptError
from tests.support.analyst_endpoint import configure_analyst
from tests.support.catalogs import catalog, node_spec, widget
from tests.support.checks import add_node, edit_surface, fresh_target, write_goal
from tests.support.goals import axis
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluate, evaluated, set_platform_config, use
from tests.support.targets import commit_all, load_yaml

pytestmark = pytest.mark.usefixtures("isolated_git")

TEMPLATE_SEED = 156680208700286
SEED_MAX = 2**64 - 1


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    return fresh_target(tmp_path)


def state_of(target: Path) -> dict[str, Any]:
    """The `status.json` of the one run the target holds."""
    [run] = (target / "output" / "evaluations").iterdir()
    status: dict[str, Any] = json.loads((run / "status.json").read_text())
    return status


def sampler_seeds(source: FakeRunSource) -> list[int]:
    return [graph["3"]["inputs"]["seed"] for graph in source.submitted]


def recorded_seeds(manifest: dict[str, Any]) -> list[dict[str, int]]:
    return [replica["seeds"] for replica in manifest["replicas"]]


def pin_sampler_seed(target: Path, value: int) -> None:
    write_goal(
        target,
        axes=[axis("quality", 1)],
        pinned_inputs=[{"node_id": "3", "key": "seed", "value": value}],
    )


def drop_sampler_seed(target: Path) -> None:
    path = target / "template.json"
    template = json.loads(path.read_text())
    del template["3"]["inputs"]["seed"]
    path.write_text(json.dumps(template, indent=2) + "\n")
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].pop("seed"))


# E1, E5: how many replicas run


def test_four_seed_replicas_run_by_default_each_with_its_own_seed_in_its_own_graph(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    seeds = sampler_seeds(source)
    assert len(seeds) == 4
    assert len(set(seeds)) == 4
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
    set_platform_config(target, seed_replicas=count)
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert len(source.submitted) == count
    assert len(manifest["replicas"]) == count
    assert len(set(sampler_seeds(source))) == count


# E3: how a seed resolves


def test_evaluating_the_same_target_state_twice_reproduces_the_seeds(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = FakeRunSource(), FakeRunSource()
    use(monkeypatch, first)
    evaluated(target)
    use(monkeypatch, second)
    evaluated(target)

    assert sampler_seeds(first) == sampler_seeds(second)


def test_a_later_commit_does_not_change_the_seeds_because_the_chain_seed_is_the_first_commit(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = FakeRunSource()
    use(monkeypatch, before)
    evaluated(target)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"steps": 7}))
    commit_all(target)
    after = FakeRunSource()
    use(monkeypatch, after)
    evaluated(target)

    assert after.submitted[0]["3"]["inputs"]["steps"] == 7
    assert sampler_seeds(after) == sampler_seeds(before)


def test_the_chain_seed_override_decides_the_draws(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def seeds_with(directory: str, chain_seed: int | None) -> list[int]:
        (tmp_path / directory).mkdir()
        target = fresh_target(tmp_path / directory)
        if chain_seed is not None:
            set_platform_config(target, chain_seed=chain_seed)
        source = FakeRunSource()
        use(monkeypatch, source)
        evaluated(target)
        return sampler_seeds(source)

    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    one, same_one_elsewhere = seeds_with("a", 1), seeds_with("b", 1)
    two, derived = seeds_with("c", 2), seeds_with("d", None)

    assert one == same_one_elsewhere
    assert len({tuple(one), tuple(two), tuple(derived)}) == 3


def test_a_goal_pin_holds_the_seed_in_one_replica_and_is_reported_goal_pinned(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin_sampler_seed(target, 7)
    source = FakeRunSource()
    use(monkeypatch, source)

    evaluation, manifest = evaluated(target)

    assert sampler_seeds(source) == [7]
    assert recorded_seeds(manifest) == [{"3.seed": 7}]
    expected = {"label": "goal_pinned", "source": "goal_pin"}
    assert manifest["seed_strategy"] == expected
    assert evaluation["details"]["seed_strategy"] == expected


def test_a_goal_pin_wins_over_a_surface_value(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin_sampler_seed(target, 7)
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"seed": 99}))
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert sampler_seeds(source) == [7]
    assert manifest["seed_strategy"]["label"] == "goal_pinned"


def test_a_surface_value_differing_from_the_template_clamps_the_seed_for_isolation(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit_surface(target, "sampler.yaml", lambda doc: doc["3"].update({"seed": 42}))
    source = FakeRunSource()
    use(monkeypatch, source)

    evaluation, manifest = evaluated(target)

    assert sampler_seeds(source) == [42]
    assert len(manifest["replicas"]) == 1
    expected = {"label": "clamped_for_isolation", "source": "surface"}
    assert manifest["seed_strategy"] == expected
    assert evaluation["details"]["seed_strategy"] == expected


def test_an_unaltered_surface_seed_is_drawn_over_and_reported_random(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert load_yaml(target / "surfaces" / "sampler.yaml")["3"]["seed"] == TEMPLATE_SEED
    source = FakeRunSource()
    use(monkeypatch, source)

    evaluation, manifest = evaluated(target)

    assert TEMPLATE_SEED not in sampler_seeds(source)
    expected = {"label": "random", "source": "random"}
    assert manifest["seed_strategy"] == expected
    assert evaluation["details"]["seed_strategy"] == expected


def test_each_seed_input_resolves_on_its_own_a_pinned_one_holds_while_another_is_drawn(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_node(target, "11", "RandomNoise", {"noise_seed": 5})
    pin_sampler_seed(target, 7)
    source = FakeRunSource()
    use(monkeypatch, source)

    _, manifest = evaluated(target)

    assert len(source.submitted) == 4
    assert {s["3.seed"] for s in recorded_seeds(manifest)} == {7}
    drawn = [graph["11"]["inputs"]["noise_seed"] for graph in source.submitted]
    assert len(set(drawn)) == 4
    assert [s["11.noise_seed"] for s in recorded_seeds(manifest)] == drawn
    assert manifest["seed_strategy"]["label"] == "random"


def test_a_target_with_no_seed_input_renders_one_replica_and_says_so(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drop_sampler_seed(target)
    source = FakeRunSource()
    use(monkeypatch, source)

    evaluation, manifest = evaluated(target)

    assert len(source.submitted) == 1
    assert recorded_seeds(manifest) == [{}]
    expected = {"label": "no_seed_inputs", "source": "none"}
    assert manifest["seed_strategy"] == expected
    assert evaluation["details"]["seed_strategy"] == expected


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
    prepared, run = source.catalog_requests  # read to prepare the files, then to stage the run
    assert prepared == run
    assert {"KSampler", "SaveImage", "RandomNoise"} <= run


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


def test_a_last_replica_rejected_after_the_others_settled_is_measured_as_a_partial_run(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_platform_config(target, seed_replicas=2)
    rejection = ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow")
    source = FakeRunSource(fault_at={"submit": (2, rejection)})
    use(monkeypatch, source)
    endpoint = configure_analyst(target, monkeypatch)

    evaluation, manifest = evaluated(target)

    assert source.count("submit") == 2
    assert len(endpoint.requests) == 1  # the one verified image is measured when asked
    assert (manifest["state"], manifest["failure"]) == ("complete", None)
    assert state_of(target)["state"] == "complete"  # never failed before the manifest it reads
    accepted, rejected = manifest["replicas"]
    assert [o["status"] for o in accepted["outputs"]] == ["scored"]
    assert [o["status"] for o in rejected["outputs"]] == ["missing"]  # the gap stays a gap
    assert rejected["outputs"][0]["missing_evidence"]
    assert "weighted_blend" in evaluation["aggregate_metrics"]
    [run] = (target / "output" / "evaluations").iterdir()
    journal = json.loads((run / "execution.json").read_text())
    assert [(r["replica"], r["state"]) for r in journal["receipts"]] == [
        (0, "accepted"), (1, "rejected")
    ]  # no receipt is invented for the rejected slot
    held = journal["evidence"]
    assert held["failure"] is None
    refused = held["replicas"][1]
    assert refused["prompt_id"] is None and refused["graph_sha256"]
    assert refused["failure"]["message"] == "ComfyUI rejected the workflow"


def test_a_rejection_that_stopped_later_replicas_is_not_measured_even_with_one_image(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rejection = ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow")
    source = FakeRunSource(fault_at={"submit": (2, rejection)})  # two attempts of four
    use(monkeypatch, source)
    endpoint = configure_analyst(target, monkeypatch)

    result = evaluate(target)

    assert result.exit_code == 1
    assert endpoint.requests == []
    assert state_of(target)["state"] == "failed"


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
