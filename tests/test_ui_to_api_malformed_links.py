"""R6 at conversion: a broken `links` table is a structured error, never a bare exception."""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import ui_to_api
from tests.support.catalogs import t2i_catalog
from tests.support.ui import load_fixture


def convert(document: dict[str, Any]) -> None:
    ui_to_api(document, t2i_catalog())


def test_an_input_naming_a_link_missing_from_the_table_is_invalid_workflow() -> None:
    document = load_fixture("t2i_ui.json")
    document["links"] = [link for link in document["links"] if link[0] != 4]

    with pytest.raises(ComfyOptError) as raised:
        convert(document)

    assert raised.value.code == "invalid_workflow"
    assert raised.value.details["link_id"] == 4


def test_a_missing_link_behind_a_reroute_is_invalid_workflow() -> None:
    document = load_fixture("t2i_ui.json")
    reroute = {
        "id": 20, "type": "Reroute", "mode": 0,
        "inputs": [{"name": "", "type": "CLIP", "link": 21}],
        "outputs": [{"name": "", "type": "CLIP", "links": [2], "slot_index": 0}],
    }
    document["nodes"].append(reroute)
    # Node 6's clip input now reads from the reroute (link 2 is rewritten to start there), and
    # the reroute's own input names a link the table does not hold.
    document["links"] = [
        [2, 20, 0, 6, 0, "CLIP"] if link[0] == 2 else link for link in document["links"]
    ]

    with pytest.raises(ComfyOptError) as raised:
        convert(document)

    assert raised.value.code == "invalid_workflow"
    assert raised.value.details["link_id"] == 21


@pytest.mark.parametrize("entry", [[3], [], None, "ab", 7])
def test_a_malformed_links_entry_is_invalid_workflow(entry: Any) -> None:
    document = load_fixture("t2i_ui.json")
    document["links"][2] = entry

    with pytest.raises(ComfyOptError) as raised:
        convert(document)

    assert raised.value.code == "invalid_workflow"
