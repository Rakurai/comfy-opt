"""R6: the server's `strip` conversion against comfy-opt's own, on the 13-node fixture.

A cross-check, not a gate on equality: the test fails only if a conversion cannot run, and it
records every difference in `conversion_crosscheck.json` for the primer's UI-to-API section.
Import never calls the server's conversion. The fixture's ground truth is the frontend's own
export (`conversion_13_frontend_api.json`); its INTConstant needs the KJNodes pack installed
for comfy-opt's conversion, and a missing pack is reported, not hidden.
"""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import required_node_types, ui_to_api
from tests.smoke.live import comfyui_url, write_report
from tests.support.ui import load_fixture

pytestmark = pytest.mark.smoke


def differences(left: Any, right: Any, path: str = "") -> list[str]:
    """Every place two JSON values differ, as `path: left != right` lines."""
    if isinstance(left, dict) and isinstance(right, dict):
        found = [f"{path}/{k}: only on the left" for k in left.keys() - right.keys()]
        found += [f"{path}/{k}: only on the right" for k in right.keys() - left.keys()]
        for key in left.keys() & right.keys():
            found += differences(left[key], right[key], f"{path}/{key}")
        return sorted(found)
    return [] if left == right else [f"{path}: {left!r} != {right!r}"]


def test_server_strip_and_comfy_opt_conversion_are_compared_and_recorded() -> None:
    ui = load_fixture("conversion_13_ui.json")
    frontend = load_fixture("conversion_13_frontend_api.json")
    with ComfyClient.connect(comfyui_url()) as client:
        stripped = client.strip_workflow(ui)
        try:
            own: dict[str, Any] | None = dict(
                ui_to_api(ui, client.node_catalog(required_node_types(ui)))
            )
            own_error = None
        except ComfyOptError as error:
            own, own_error = None, error.to_wire()

    write_report(
        "conversion_crosscheck.json",
        {
            "server_notes": stripped.notes,
            "own_error": own_error,
            "server_vs_frontend": differences(stripped.graph, frontend),
            "own_vs_frontend": None if own is None else differences(own, frontend),
            "server_vs_own": None if own is None else differences(stripped.graph, own),
        },
    )

    assert stripped.graph
