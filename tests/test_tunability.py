"""R2: pin over freeze over tunable at node-and-key granularity; trust never freezes a field."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from comfy_opt.core.goal import PinnedInput
from comfy_opt.core.policy import FreezeEntry
from comfy_opt.core.tuning import resolve_tunability
from tests.support.goals import goal_document, load
from tests.support.ui import load_fixture


def template() -> dict[str, Any]:
    """The text-to-image template; node 3 is the sampler with seed, steps and cfg values."""
    document: dict[str, Any] = load_fixture("t2i_api_expected.json")
    return document


def pin(node_id: str, key: str, value: Any = 1) -> PinnedInput:
    return PinnedInput(node_id=node_id, key=key, value=value)


def freeze(node_id: str, key: str) -> FreezeEntry:
    return FreezeEntry(node_id=node_id, key=key)


def test_everything_is_tunable_without_pins_or_freezes() -> None:
    tunability = resolve_tunability(template(), [], [])

    assert tunability.is_tunable("3", "seed")
    assert tunability.is_tunable("3", "cfg")
    assert tunability.is_tunable("6", "text")
    assert tunability.held_by("3", "seed") is None


def test_a_pin_holds_seed_over_a_freeze_and_a_freeze_holds_cfg() -> None:
    tunability = resolve_tunability(
        template(), [pin("3", "seed")], [freeze("3", "seed"), freeze("3", "cfg")]
    )

    assert tunability.held_by("3", "seed") == "pin"
    assert tunability.held_by("3", "cfg") == "freeze"
    assert tunability.held_by("3", "steps") is None
    assert not tunability.is_tunable("3", "seed")
    assert not tunability.is_tunable("3", "cfg")
    assert tunability.is_tunable("3", "steps")


def test_a_freeze_holds_only_its_own_key() -> None:
    tunability = resolve_tunability(template(), [], [freeze("3", "cfg")])

    assert tunability.held_by("3", "cfg") == "freeze"
    assert tunability.is_tunable("3", "steps")
    assert tunability.is_tunable("3", "seed")
    assert tunability.is_tunable("5", "width")


def test_the_same_key_on_another_node_is_not_held() -> None:
    other = deepcopy(template())
    other["10"] = {"class_type": "KSampler", "inputs": {"seed": 5, "cfg": 7}}

    tunability = resolve_tunability(other, [pin("3", "seed")], [freeze("3", "cfg")])

    assert tunability.is_tunable("10", "seed")
    assert tunability.is_tunable("10", "cfg")


def test_a_pin_alone_holds_its_key() -> None:
    tunability = resolve_tunability(template(), [pin("5", "width", 768)], [])

    assert tunability.held_by("5", "width") == "pin"
    assert not tunability.is_tunable("5", "width")
    assert tunability.is_tunable("5", "height")


def test_a_pin_whose_value_is_withheld_as_trusted_still_holds_its_key() -> None:
    document = goal_document(pinned_inputs=[{"node_id": "3", "key": "seed", "trusted": True}])
    sidecar = {"pinned_input_values": {"3": {"seed": 4242}}}
    pins = load(document, sidecar).goal.pinned_inputs

    assert pins[0].value is None
    tunability = resolve_tunability(template(), pins, [])
    assert tunability.held_by("3", "seed") == "pin"
    assert not tunability.is_tunable("3", "seed")


def test_a_trusted_reference_in_a_value_does_not_freeze_its_field() -> None:
    document = template()
    document["6"]["inputs"]["text"] = "{{positive_prompt}}"

    tunability = resolve_tunability(document, [], [])

    assert tunability.held_by("6", "text") is None
    assert tunability.is_tunable("6", "text")
    assert tunability.is_tunable("7", "text")


def test_a_connection_is_not_a_tunable_parameter() -> None:
    tunability = resolve_tunability(template(), [], [])

    assert not tunability.is_tunable("3", "model")
    assert not tunability.is_tunable("6", "clip")


def test_a_node_or_key_the_template_lacks_is_not_tunable_but_a_hold_on_it_is_recorded() -> None:
    tunability = resolve_tunability(template(), [pin("99", "seed")], [freeze("3", "nope")])

    assert not tunability.is_tunable("99", "seed")
    assert not tunability.is_tunable("3", "nope")
    assert tunability.held_by("99", "seed") == "pin"
    assert tunability.held_by("3", "nope") == "freeze"
    assert tunability.held_by("99", "other") is None


def test_resolving_does_not_change_the_template() -> None:
    document = template()
    before = deepcopy(document)

    resolve_tunability(document, [pin("3", "seed")], [freeze("3", "cfg")])

    assert document == before
