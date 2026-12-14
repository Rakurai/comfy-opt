"""R5: a fixed seed submitted through the facade runs with exactly that seed.

The independent oracle is ComfyUI's own `/history` record of the run, read over HTTP, not
anything the MCP server reports. One image run; the engineer's workflow is named by
`COMFY_OPT_SMOKE_WORKFLOW`. Record the report in the primer (Behavior that matters, Seeds).
"""

from __future__ import annotations

import json
from urllib.request import urlopen

import pytest

from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.workflow_format import required_node_types, ui_to_api
from tests.smoke.live import comfyui_url, smoke_workflow, write_report

pytestmark = pytest.mark.smoke

FIXED_SEED = 42


def test_fixed_seed_appears_unchanged_in_comfyuis_history_of_the_run() -> None:
    ui = smoke_workflow()
    with ComfyClient.connect(comfyui_url()) as client:
        graph = ui_to_api(ui, client.node_catalog(required_node_types(ui)))
        samplers = [i for i, node in graph.items() if node["class_type"] == "KSampler"]
        assert samplers, "the smoke workflow needs a KSampler"
        for node_id in samplers:
            graph[node_id]["inputs"]["seed"] = FIXED_SEED
        prompt_id = client.submit(graph)
        outcome = client.await_completion(prompt_id, timeout_s=900)

    with urlopen(f"{comfyui_url()}/history/{prompt_id}") as response:  # noqa: S310
        record = json.loads(response.read())[prompt_id]
    ran_with = {i: record["prompt"][2][i]["inputs"]["seed"] for i in samplers}
    write_report(
        "seed_check.json",
        {"requested": FIXED_SEED, "ran_with": ran_with, "status": outcome.status},
    )

    assert outcome.status == "success"
    assert set(ran_with.values()) == {FIXED_SEED}
