"""E2, E3, E4: seed detection, resolution, draws and strategy as a pure module.

Expected values are written from `docs/model.md` (Seeds and replicas), not from the formula:
tests assert properties (precedence, determinism, range, distinctness) and the stated labels.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest

from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.seeds import (
    SEED_LIMIT,
    SeedPlan,
    chain_seed,
    detect_seed_inputs,
    draw_seed,
    plan_seeds,
)
from comfy_opt.core.workflow_format import ApiWorkflow
from tests.support.catalogs import catalog, node_spec, widget

CUSTOM = node_spec("CustomSampler", widget("rng", control_after_generate=True), widget("steps"))
NOTHING: ApiWorkflow = {"1": {"class_type": "A", "inputs": {"steps": 1}}}


def template() -> ApiWorkflow:
    return {
        "3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 20, "model": ["1", 0]}},
        "4": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 9, "add_noise": True}},
    }


def with_surface_override() -> ApiWorkflow:
    graph = template()
    graph["4"]["inputs"]["noise_seed"] = 77
    return graph


def pin(node_id: str, key: str) -> PinnedInput:
    return PinnedInput(node_id=node_id, key=key, value=1)


def plan(
    graph: ApiWorkflow | None = None,
    *,
    tmpl: ApiWorkflow | None = None,
    pins: tuple[PinnedInput, ...] = (),
    chain: int = 11,
    run: str = "evaluate",
    replicas: int = 4,
) -> SeedPlan:
    base = template()
    return plan_seeds(graph or base, tmpl or base, None, pins, chain, run, replicas)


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


def test_a_non_integer_value_marked_by_the_catalog_is_not_a_seed_input() -> None:
    graph: ApiWorkflow = {"1": {"class_type": "CustomSampler", "inputs": {"rng": "random"}}}

    assert detect_seed_inputs(graph, catalog(CUSTOM))[0] == ()


def test_pin_beats_surface_override_beats_draw() -> None:
    graph = with_surface_override()
    graph["3"]["inputs"]["seed"] = 99  # pinned, and different from the template
    graph["5"] = {"class_type": "KSampler", "inputs": {"seed": 1}}
    tmpl = template()
    tmpl["5"] = {"class_type": "KSampler", "inputs": {"seed": 1}}

    result = plan(graph, tmpl=tmpl, pins=(pin("3", "seed"),))

    assert dict(result.resolutions) == {
        "3.seed": "goal_pin",
        "4.noise_seed": "surface",
        "5.seed": "random",
    }
    for replica in result.replicas:
        assert replica["3.seed"] == 99
        assert replica["4.noise_seed"] == 77
    assert len({r["5.seed"] for r in result.replicas}) == 4


def test_a_pin_equal_to_the_template_value_is_still_a_pin() -> None:
    result = plan(pins=(pin("3", "seed"), pin("4", "noise_seed")))

    assert dict(result.resolutions) == {"3.seed": "goal_pin", "4.noise_seed": "goal_pin"}


def test_an_untouched_surface_value_is_drawn_over() -> None:
    result = plan()

    assert dict(result.resolutions) == {"3.seed": "random", "4.noise_seed": "random"}
    assert all(r["3.seed"] != 5 for r in result.replicas)


def test_draws_are_deterministic_in_range_and_distinct_across_replicas_and_inputs() -> None:
    first = plan(replicas=6)
    second = plan(replicas=6)

    assert first.replicas == second.replicas
    values = [v for replica in first.replicas for v in replica.values()]
    assert len(values) == len(set(values)) == 12
    assert all(0 <= v < SEED_LIMIT for v in values)
    assert max(values) > 2**32  # the 64-bit range, not a 32-bit one


@pytest.mark.parametrize("changed", [{"chain": 12}, {"run": "exp-001"}])
def test_each_draw_input_changes_the_draw(changed: dict[str, Any]) -> None:
    assert plan(**changed).replicas != plan().replicas


def test_draws_do_not_depend_on_per_process_string_hashing() -> None:
    code = (
        "from comfy_opt.core.seeds import draw_seed;"
        "print(draw_seed(11, 'evaluate', 2, '3.seed'))"
    )
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code],
            env={"PYTHONHASHSEED": str(salt)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for salt in (1, 2, 3)
    }

    assert outputs == {f"{draw_seed(11, 'evaluate', 2, '3.seed')}\n"}


def test_replica_count_is_one_when_nothing_is_drawn_and_the_configured_count_otherwise() -> None:
    pinned = plan(pins=(pin("3", "seed"), pin("4", "noise_seed")))

    assert pinned.replica_count == 1
    assert plan(NOTHING, tmpl=NOTHING).replica_count == 1
    assert plan(replicas=3).replica_count == 3
    assert plan(replicas=1).replica_count == 1


def test_no_seed_inputs_gives_one_empty_replica() -> None:
    result = plan(NOTHING, tmpl=NOTHING)

    assert result.replicas == ({},)
    assert result.inputs == ()


def test_strategy_label_and_source_for_each_case() -> None:
    cases = {
        "random": plan(),
        "goal_pinned": plan(pins=(pin("3", "seed"), pin("4", "noise_seed"))),
        "surface_and_pin": plan(with_surface_override(), pins=(pin("3", "seed"),)),
        "pin_and_draw": plan(pins=(pin("3", "seed"),)),
        "surface_and_draw": plan(with_surface_override()),
        "none": plan(NOTHING, tmpl=NOTHING),
    }

    assert {k: v.strategy.as_mapping() for k, v in cases.items()} == {
        "random": {"label": "random", "source": "random"},
        "goal_pinned": {"label": "goal_pinned", "source": "goal_pin"},
        "surface_and_pin": {"label": "clamped_for_isolation", "source": "surface"},
        "pin_and_draw": {"label": "random", "source": "random"},
        "surface_and_draw": {"label": "clamped_for_isolation", "source": "surface"},
        "none": {"label": "no_seed_inputs", "source": "none"},
    }


def test_a_surface_override_with_a_pin_runs_one_replica() -> None:
    result = plan(with_surface_override(), pins=(pin("3", "seed"),))

    assert result.replica_count == 1


def test_the_chain_seed_derives_from_the_first_commit_alone() -> None:
    first = "a" * 40

    assert chain_seed(first) == chain_seed(first)
    assert chain_seed(first) != chain_seed("b" * 40)
    assert 0 <= chain_seed(first) < SEED_LIMIT


def test_the_configured_chain_seed_beats_derivation() -> None:
    assert chain_seed("a" * 40, 123) == 123
    assert chain_seed("b" * 40, 123) == 123
    assert chain_seed("a" * 40, 0) == 0
