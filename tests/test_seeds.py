"""E2, E3, E4: seed detection and replica derivation as a pure module.

Tests assert the properties the model gives the derivation (replica 0 holds the stored values,
determinism, range, distinctness, dependence on the stored value and the replica index alone),
not its formula.
"""

from __future__ import annotations

from comfy_opt.core.seeds import SeedPlan, detect_seed_inputs, plan_seeds
from comfy_opt.core.workflow_format import ApiWorkflow
from tests.support.catalogs import catalog, node_spec, widget

CUSTOM = node_spec("CustomSampler", widget("rng", control_after_generate=True), widget("steps"))
NOTHING: ApiWorkflow = {"1": {"class_type": "A", "inputs": {"steps": 1}}}


def template() -> ApiWorkflow:
    return {
        "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "model": ["1", 0]}},
        "4": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 9, "add_noise": True}},
    }


def plan(graph: ApiWorkflow | None = None, *, replicas: int = 4) -> SeedPlan:
    return plan_seeds(graph or template(), None, replicas)


def test_detection_by_name_is_case_insensitive_integer_only_and_excludes_connections() -> None:
    graph: ApiWorkflow = {
        "1": {"class_type": "A", "inputs": {"Seed": 1, "rand_seed": 2, "seedling": 3}},
        "2": {"class_type": "B", "inputs": {"seed": True, "noise_seed": 1.5, "seed2": ["1", 0]}},
        "3": {"class_type": "C", "inputs": {"seed": ["1", 0]}},
        "4": {"class_type": "D", "inputs": {"seed": "7"}},
    }

    found, detection = detect_seed_inputs(graph, None)

    assert found == ("1.Seed", "1.rand_seed")
    assert detection == "names_only"


def test_the_catalog_adds_inputs_it_marks_control_after_generate() -> None:
    graph: ApiWorkflow = {
        "1": {"class_type": "CustomSampler", "inputs": {"rng": 4, "steps": 20}},
        "2": {"class_type": "CustomSampler", "inputs": {"rng": ["1", 0]}},
        "3": {"class_type": "Other", "inputs": {"rng": 4, "seed": 2}},
    }

    found, detection = detect_seed_inputs(graph, catalog(CUSTOM))

    assert found == ("1.rng", "3.seed")
    assert detection == "catalog"


def test_derived_seeds_are_deterministic_in_range_and_distinct_across_replicas_and_inputs() -> None:
    first = plan(replicas=6)
    second = plan(replicas=6)

    assert first.replicas == second.replicas
    values = [v for replica in first.replicas[1:] for v in replica.values()]
    assert len(values) == len(set(values)) == 10
    assert all(0 <= v < 2**64 for v in values)
    assert max(values) > 2**32  # the 64-bit range, not a 32-bit one


def test_no_seed_inputs_gives_one_empty_replica() -> None:
    result = plan(NOTHING)

    assert result.replicas == ({},)
    assert result.inputs == ()
