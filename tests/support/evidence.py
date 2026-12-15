"""Evidence a runner would have left, built on disk for tests of what reads it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import (
    Failure,
    OutputEvidence,
    ReferenceRecord,
    ReplicaEvidence,
    RunEvidence,
)
from tests.support.png import png_bytes

DECODED = "decoded"
MISSING = "missing"
UNDECODED = "undecoded"


def build_run(
    root: Path,
    slots: Sequence[tuple[str, str]] = (("9", DECODED),),
    *,
    failure: Failure | None = None,
    references: Sequence[ReferenceRecord] = (),
    seeds: dict[str, int] | None = None,
) -> tuple[RunEvidence, RunDirectory]:
    """A run directory under `root` with one replica; each slot is (node ID, how it ended).

    Decoded slots retain a real image, undecoded ones a truncated file, missing ones nothing.
    """
    run = RunDirectory.create(root, "r1")
    outputs: list[OutputEvidence] = []
    for node_id, how in slots:
        if how == MISSING:
            outputs.append(OutputEvidence(node_id=node_id, output_index=0, missing=True))
            continue
        folder = run.output_dir(0, node_id, 0)
        data = png_bytes() if how == DECODED else png_bytes(64, 64)[:40]
        (folder / "out.png").write_bytes(data)
        fields: dict[str, Any] = {"decoded": how == DECODED, "sha256": "ab" * 32}
        if how == DECODED:
            fields.update(width=8, height=4)
        else:
            fields["error"] = "image file is truncated"
        outputs.append(
            OutputEvidence(
                node_id=node_id,
                output_index=0,
                file=f"outputs/replica-0/{node_id}-0/out.png",
                **fields,
            )
        )
    if failure is not None:
        run.write_status("failed", failure)
    evidence = RunEvidence(
        run_id="r1",
        run_dir=str(run.path),
        graph_sha256="g" * 64,
        prompt_id="p1",
        replicas=(ReplicaEvidence(index=0, seeds=seeds or {"3.seed": 42}, outputs=tuple(outputs)),),
        references=tuple(references),
        failure=failure,
        logs="a log line",
    )
    return evidence, run
