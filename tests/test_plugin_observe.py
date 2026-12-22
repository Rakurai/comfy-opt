"""R5: with an empty rubric observe still records every output and computes nothing.

The wire answer is empty because an `Observation` answers a question and an empty rubric asks
none. The observation records are local evidence beside the outputs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.support.plugin import (
    edit_workflow,
    execution_request,
    make_plugin,
    observation_request,
    workflow_project,
)
from tests.support.png import png_bytes, truncated_png
from tests.support.run_source import FakeRunSource

COMPUTED = {"score", "answer", "value", "verdict", "summary", "measurement"}
SECOND_SAVE = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "b"}}


def observed(tmp_path: Path) -> tuple[list[Any], dict[str, Any], Path]:
    project = workflow_project(tmp_path)
    edit_workflow(project, lambda w: w.update({"10": SECOND_SAVE}))
    source = FakeRunSource(
        outputs={"9": ("good.png",), "10": ("bad.png",)},
        file_bytes={"good.png": png_bytes(8, 4), "bad.png": truncated_png()},
    )
    plugin = make_plugin(source)
    request = execution_request(project, tmp_path / "evidence")
    result = plugin.execute(request)
    answers = list(plugin.observe(observation_request(request, result)))
    records = json.loads((tmp_path / "evidence" / "observations.json").read_text())
    return answers, {r["output_id"]: r for r in records["outputs"]}, tmp_path / "evidence"


def test_an_empty_rubric_yields_no_answer(tmp_path: Path) -> None:
    answers, _, _ = observed(tmp_path)

    assert answers == []


def test_each_output_has_one_record_with_identity_file_digest_dimensions_and_decode_status(
    tmp_path: Path,
) -> None:
    _, records, evidence_dir = observed(tmp_path)

    assert set(records) == {"sample-1/9-0", "sample-1/10-0"}
    good = records["sample-1/9-0"]
    assert good["sample_id"] == "sample-1"
    assert good["file"] == "outputs/sample-1/9-0/good.png"
    assert good["sha256"].startswith("sha256:")
    assert (good["width"], good["height"], good["decoded"]) == (8, 4, True)
    assert (evidence_dir / good["file"]).is_file()


def test_an_undecodable_output_keeps_its_record_and_digest(tmp_path: Path) -> None:
    _, records, _ = observed(tmp_path)

    bad = records["sample-1/10-0"]
    assert bad["decoded"] is False
    assert bad["sha256"].startswith("sha256:")
    assert bad.get("width") is None


def test_no_record_carries_a_number_the_plugin_computed(tmp_path: Path) -> None:
    _, records, _ = observed(tmp_path)

    assert all(COMPUTED.isdisjoint(record) for record in records.values())
