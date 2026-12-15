"""R3: the node-catalog fixture is recorded from, and agrees with, a live pinned server.

Run by the engineer after `scripts/record_node_info_fixture.py`. Authorized live environment
only (see docs/agents/workflow.md).
"""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.errors import ComfyOptError
from tests.smoke.live import comfyui_url
from tests.support.mcp_fakes import ScriptedSession, client_over, node_info_replying
from tests.support.ui import load_fixture

pytestmark = pytest.mark.smoke


def outcome(client: ComfyClient, node_type: str) -> Any:
    """What the facade makes of one filter: the node's spec, absence, or the error code."""
    try:
        return client.node_catalog([node_type]).nodes.get(node_type)
    except ComfyOptError as error:
        return error.code


def test_fixture_was_recorded_from_a_live_server_not_hand_built() -> None:
    provenance = load_fixture("node_info_pinned.json")["provenance"]

    assert provenance["status"] == "recorded", "run scripts/record_node_info_fixture.py"


def test_each_recorded_answer_reads_the_same_as_the_live_answer_to_the_same_query() -> None:
    calls = load_fixture("node_info_pinned.json")["calls"]

    with ComfyClient.connect(comfyui_url()) as live:
        for call in calls:
            node_type = call["arguments"]["node_type"]
            replayed = client_over(ScriptedSession(node_info_replying(call["text"])))
            with replayed:
                assert outcome(live, node_type) == outcome(replayed, node_type), node_type
