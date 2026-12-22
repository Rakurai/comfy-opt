"""The plugin's `observe` hook for an empty rubric: record every output and compute nothing.

An `Observation` answers a question and an empty rubric asks none, so the hook returns nothing
on the wire. It writes `observations.json` in the evidence directory: one record per output with
its identity, evidence path, digest, dimensions and decode status. Each file is read again,
because `observe` receives only the request and the result. The hook contacts no ComfyUI and
changes no output file.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from clo.models.plugin import Observation, ObservationRequest, OutputRecord

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.media import probe_image
from comfy_opt.plugin import evidence

OBSERVATIONS_FILE = "observations.json"


def observe_outputs(request: ObservationRequest) -> Sequence[Observation]:
    """Write the observation records for `request.result.outputs`; answer no question.

    Raises `ComfyOptError` (`unsupported_rubric`) when the rubric holds questions, which this
    hook does not answer, before anything is written.
    """
    if request.questions:
        raise ComfyOptError(
            "unsupported_rubric",
            f"observe cannot answer {len(request.questions)} rubric question(s) yet; "
            "only an empty rubric is supported",
            {"questions": str(len(request.questions))},
        )
    evidence_dir = request.request.evidence_dir
    records = [_record(evidence_dir, output) for output in request.result.outputs]
    _write(evidence_dir, {"outputs": records})
    return []


def _record(evidence_dir: Path, output: OutputRecord) -> dict[str, Any]:
    reference = output.evidence
    stored = evidence.locate(evidence_dir, reference.path)
    probe = probe_image(stored) if stored is not None else None
    record: dict[str, Any] = {
        "output_id": output.output_id,
        "sample_id": output.sample_id,
        "file": reference.path,
        "sha256": (
            evidence.DIGEST_PREFIX + probe.sha256
            if probe is not None and probe.sha256 is not None
            else reference.digest
        ),
        "decoded": probe is not None and probe.decoded,
    }
    if probe is not None and probe.decoded:
        record["width"] = probe.width
        record["height"] = probe.height
    return record


def _write(evidence_dir: Path, document: dict[str, Any]) -> None:
    handle, temporary = tempfile.mkstemp(dir=evidence_dir, prefix=f".{OBSERVATIONS_FILE}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(document, file, indent=2)
            file.write("\n")
        os.replace(temporary, evidence_dir / OBSERVATIONS_FILE)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
