"""Evidence a runner would have left, built on disk for tests of what reads it."""

from __future__ import annotations

import hashlib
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


type Slot = tuple[str, str] | tuple[str, str, str]
"""(node ID, how it ended), plus an image identity: slots that share one have the same bytes."""


def digest(identity: str) -> str:
    return hashlib.sha256(identity.encode()).hexdigest()


def build_replicas(
    root: Path,
    replicas: Sequence[Sequence[Slot]],
    *,
    failure: Failure | None = None,
    references: Sequence[ReferenceRecord] = (),
    seeds: Sequence[dict[str, int]] | None = None,
) -> tuple[RunEvidence, RunDirectory]:
    """A run directory under `root` with one replica per entry of `replicas`.

    Decoded slots retain a real image, undecoded ones a truncated file, missing ones nothing.
    A slot's hash is that of its image identity, the third element when given and otherwise
    unique to the slot, so slots are distinct images unless the test says they are the same.
    """
    run = RunDirectory.create(root, "r1")
    built: list[ReplicaEvidence] = []
    for index, slots in enumerate(replicas):
        outputs: list[OutputEvidence] = []
        for slot in slots:
            node_id, how = slot[0], slot[1]
            if how == MISSING:
                outputs.append(OutputEvidence(node_id=node_id, output_index=0, missing=True))
                continue
            identity = slot[2] if len(slot) == 3 else f"{index}:{node_id}"
            folder = run.output_dir(index, node_id, 0)
            data = png_bytes() if how == DECODED else png_bytes(64, 64)[:40]
            (folder / "out.png").write_bytes(data)
            fields: dict[str, Any] = {"decoded": how == DECODED, "sha256": digest(identity)}
            if how == DECODED:
                fields.update(width=8, height=4)
            else:
                fields["error"] = "image file is truncated"
            outputs.append(
                OutputEvidence(
                    node_id=node_id,
                    output_index=0,
                    file=f"outputs/replica-{index}/{node_id}-0/out.png",
                    **fields,
                )
            )
        held = seeds[index] if seeds is not None else {"3.seed": 42}
        built.append(ReplicaEvidence(index=index, seeds=held, outputs=tuple(outputs)))
    if failure is not None:
        run.write_status("failed", failure)
    evidence = RunEvidence(
        run_id="r1",
        run_dir=str(run.path),
        graph_sha256="g" * 64,
        prompt_id="p1",
        replicas=tuple(built),
        references=tuple(references),
        failure=failure,
        logs="a log line",
    )
    return evidence, run


def build_run(
    root: Path,
    slots: Sequence[Slot] = (("9", DECODED),),
    *,
    failure: Failure | None = None,
    references: Sequence[ReferenceRecord] = (),
    seeds: dict[str, int] | None = None,
) -> tuple[RunEvidence, RunDirectory]:
    """A run directory under `root` with one replica; each slot is (node ID, how it ended)."""
    return build_replicas(
        root,
        [slots],
        failure=failure,
        references=references,
        seeds=None if seeds is None else [seeds],
    )
