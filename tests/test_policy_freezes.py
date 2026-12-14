"""R1: freezes are node and key pairs under `platform_policy.tuning`; a malformed entry fails."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from comfy_opt.core.policy import FreezeEntry, Policy, load_policy, parse_policy
from tests.support.checks import fresh_target, set_policy

pytestmark = pytest.mark.usefixtures("isolated_git")


def policy_document(frozen: Any = None, **platform: Any) -> dict[str, Any]:
    tuning: dict[str, Any] = {} if frozen is None else {"frozen": frozen}
    return {
        "objective": {"primary_metric": "weighted_blend", "direction": "maximize"},
        "platform_policy": {"tuning": tuning, **platform},
    }


def failure(document: dict[str, Any]) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        parse_policy(document)
    return raised.value


def test_freeze_entries_load_in_order_as_node_and_key_pairs() -> None:
    policy = parse_policy(
        policy_document([{"node_id": "3", "key": "cfg"}, {"node_id": "3", "key": "seed"}])
    )

    assert policy.freezes == (
        FreezeEntry(node_id="3", key="cfg"),
        FreezeEntry(node_id="3", key="seed"),
    )
    assert policy.primary_metric == "weighted_blend"


def test_a_numeric_node_id_reads_as_its_string() -> None:
    policy = parse_policy(policy_document([{"node_id": 3, "key": "cfg"}]))

    assert policy.freezes == (FreezeEntry(node_id="3", key="cfg"),)


@pytest.mark.parametrize("frozen", [None, []])
def test_no_freezes_is_an_empty_tuple(frozen: Any) -> None:
    assert parse_policy(policy_document(frozen)).freezes == ()


def test_a_policy_without_a_tuning_block_has_no_freezes() -> None:
    document = {"objective": {"primary_metric": "weighted_blend", "direction": "maximize"}}

    assert parse_policy(document).freezes == ()


def test_policy_keys_optimus_owns_are_left_alone() -> None:
    document = policy_document([{"node_id": "3", "key": "cfg"}], replicas=4)
    document["objective"]["tolerance"] = 0.1
    document["retries"] = {"proposer": 3}

    policy = parse_policy(document)

    assert policy.freezes == (FreezeEntry(node_id="3", key="cfg"),)


@pytest.mark.parametrize(
    "entry",
    [
        {"node_id": "3"},
        {"key": "cfg"},
        {"node_id": "3", "key": "cfg", "reason": "tested"},
        "3.cfg",
        ["3", "cfg"],
        {"node_id": ["3"], "key": "cfg"},
        {"node_id": "3", "key": 7},
        {"node_id": "", "key": "cfg"},
        {"node_id": "3", "key": ""},
        {"node_id": "3", "key": "cfg"},
    ],
    ids=[
        "no key", "no node", "extra field", "bare string", "pair as a list", "node id a list",
        "key not a string", "empty node", "empty key", "duplicate of entry 0",
    ],
)
def test_a_malformed_entry_fails_the_load_naming_its_position(entry: Any) -> None:
    error = failure(policy_document([{"node_id": "3", "key": "cfg"}, entry]))

    assert error.code == "invalid_policy"
    assert error.details["file"] == "clo/policy.yaml"
    assert "frozen entry #1" in error.message


def test_a_list_of_freezes_that_is_not_a_list_fails() -> None:
    error = failure(policy_document({"node_id": "3", "key": "cfg"}))

    assert error.code == "invalid_policy"
    assert error.details["file"] == "clo/policy.yaml"


def test_a_policy_without_a_primary_metric_fails() -> None:
    error = failure({"platform_policy": {"tuning": {"frozen": []}}})

    assert error.code == "invalid_policy"


def test_invalid_policy_belongs_to_the_closed_error_code_set() -> None:
    assert "invalid_policy" in ERROR_CODES


def test_the_policy_import_writes_loads_with_the_blend_and_no_freezes(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)

    assert load_policy(target) == Policy(primary_metric="weighted_blend", freezes=())


def test_freezes_written_to_the_policy_file_load_back(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    set_policy(target, frozen=[{"node_id": "3", "key": "seed"}, {"node_id": 5, "key": "width"}])

    assert load_policy(target).freezes == (
        FreezeEntry(node_id="3", key="seed"),
        FreezeEntry(node_id="5", key="width"),
    )


def test_an_unreadable_policy_file_fails_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "clo" / "policy.yaml").write_text("objective: [unterminated\n")

    with pytest.raises(ComfyOptError) as raised:
        load_policy(target)

    assert raised.value.code == "invalid_policy"
    assert raised.value.details["file"] == "clo/policy.yaml"


def test_a_missing_policy_file_fails_naming_it(tmp_path: Path) -> None:
    target = fresh_target(tmp_path)
    (target / "clo" / "policy.yaml").unlink()

    with pytest.raises(ComfyOptError) as raised:
        load_policy(target)

    assert raised.value.code == "invalid_policy"
    assert raised.value.details["file"] == "clo/policy.yaml"
