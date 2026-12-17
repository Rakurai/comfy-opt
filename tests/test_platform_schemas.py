"""R2: the schemas optimus validates `manifest.platform_config` and `policy.platform_policy` with.

The policy schema accepts exactly what `parse_policy` accepts for the tuning freezes, so one
definition of a well-formed freeze governs both what optimus loads and what comfy-opt reads.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.policy import parse_policy

BAD_FREEZE_LISTS: list[Any] = [
    pytest.param([{"node_id": "3"}], id="missing-key"),
    pytest.param([{"key": "seed"}], id="missing-node"),
    pytest.param([{"node_id": "3", "key": "seed", "why": "x"}], id="extra-field"),
    pytest.param([{"node_id": "", "key": "seed"}], id="empty-node"),
    pytest.param([{"node_id": "3", "key": ""}], id="empty-key"),
    pytest.param(["3.seed"], id="not-a-mapping"),
    pytest.param(
        [{"node_id": "3", "key": "seed"}, {"node_id": "3", "key": "seed"}], id="duplicate"
    ),
]


def policy_schema() -> Any:
    from comfy_opt.core.platform_schemas import PlatformPolicy

    return PlatformPolicy


def config_schema() -> Any:
    from comfy_opt.core.platform_schemas import PlatformConfig

    return PlatformConfig


def test_the_policy_import_writes_validates() -> None:
    policy = policy_schema().model_validate({"tuning": {"frozen": []}})

    assert policy.tuning.frozen == ()


def test_an_absent_tuning_block_means_nothing_is_frozen() -> None:
    assert policy_schema().model_validate({}).tuning.frozen == ()


def test_freezes_load_with_string_and_integer_node_ids() -> None:
    policy = policy_schema().model_validate(
        {"tuning": {"frozen": [{"node_id": "3", "key": "cfg"}, {"node_id": 4, "key": "seed"}]}}
    )

    assert [(f.node_id, f.key) for f in policy.tuning.frozen] == [("3", "cfg"), ("4", "seed")]


@pytest.mark.parametrize("frozen", BAD_FREEZE_LISTS)
def test_a_malformed_freeze_is_rejected_by_the_schema_and_by_the_policy_reader(
    frozen: list[Any],
) -> None:
    with pytest.raises(ValidationError):
        policy_schema().model_validate({"tuning": {"frozen": frozen}})
    with pytest.raises(ComfyOptError):
        parse_policy(
            {
                "objective": {"primary_metric": "weighted_blend"},
                "platform_policy": {"tuning": {"frozen": frozen}},
            }
        )


def test_an_unknown_policy_key_is_rejected_so_a_misspelled_block_is_not_silently_ignored() -> None:
    with pytest.raises(ValidationError):
        policy_schema().model_validate({"tunning": {"frozen": []}})
    with pytest.raises(ValidationError):
        policy_schema().model_validate({"tuning": {"frozen": [], "frozn": []}})


def test_config_accepts_no_url_or_a_url() -> None:
    assert config_schema().model_validate({}).comfyui_url is None
    assert config_schema().model_validate({"comfyui_url": "http://gpu:8188"}).comfyui_url == (
        "http://gpu:8188"
    )


@pytest.mark.parametrize("document", [{"comfyui_urll": "http://x"}, {"comfyui_url": 8188}])
def test_a_misspelled_or_mistyped_config_key_is_rejected(document: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        config_schema().model_validate(document)


def test_replica_configuration_defaults_to_four_replicas_a_derived_seed_and_a_threshold() -> None:
    config = config_schema().model_validate({})

    assert config.seed_replicas == 4
    assert config.chain_seed is None
    assert config.bimodality_threshold == 0.3


def test_replica_configuration_loads_as_written() -> None:
    config = config_schema().model_validate(
        {"seed_replicas": 1, "chain_seed": 12345, "bimodality_threshold": 0.5}
    )

    assert (config.seed_replicas, config.chain_seed, config.bimodality_threshold) == (1, 12345, 0.5)


@pytest.mark.parametrize("count", [0, -1, 2.5, "4", True, None])
def test_a_replica_count_below_one_or_not_an_integer_is_rejected(count: Any) -> None:
    with pytest.raises(ValidationError):
        config_schema().model_validate({"seed_replicas": count})


@pytest.mark.parametrize("chain_seed", [1.5, "7", True])
def test_a_chain_seed_that_is_not_an_integer_is_rejected(chain_seed: Any) -> None:
    with pytest.raises(ValidationError):
        config_schema().model_validate({"chain_seed": chain_seed})


@pytest.mark.parametrize("threshold", [0, -0.1, 1.5, "0.3"])
def test_a_bimodality_threshold_outside_zero_to_one_is_rejected(threshold: Any) -> None:
    with pytest.raises(ValidationError):
        config_schema().model_validate({"bimodality_threshold": threshold})
