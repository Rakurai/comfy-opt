"""R2 and R4: the runner's evidence, its artifact encoding, and the comparable-output test.

`comparable` is true only when no failure was recorded and at least one output decoded
cleanly; the failure-evaluator route keys on that signal alone.
"""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.core.run_record import (
    Failure,
    OutputEvidence,
    ReferenceRecord,
    ReplicaEvidence,
    RunEvidence,
)


def out(node_id: str = "9", index: int = 0, **fields: Any) -> OutputEvidence:
    defaults: dict[str, Any] = {"file": "outputs/f.png", "sha256": "ab", "decoded": True}
    return OutputEvidence(node_id=node_id, output_index=index, **{**defaults, **fields})


def evidence(
    *outputs: OutputEvidence, failure: Failure | None = None, logs: str | None = "line"
) -> RunEvidence:
    return RunEvidence(
        run_id="r1",
        run_dir="/tmp/r1",
        graph_sha256="g" * 64,
        prompt_id="p1",
        replicas=(ReplicaEvidence(index=0, seeds={"3.seed": 42}, outputs=outputs),),
        references=(
            ReferenceRecord(
                node_id="10", image="input/ref.png", sha256="c", uploaded_as="s.png"
            ),
        ),
        failure=failure,
        logs=logs,
    )


@pytest.mark.parametrize(
    ("label", "run", "expected"),
    [
        ("accepted and decoded", evidence(out()), True),
        (
            "one of two outputs decoded",
            evidence(out("9"), out("20", decoded=False, error="x")),
            True,
        ),
        (
            "rejected at submit",
            evidence(failure=Failure(phase="submit", code="comfy_rejected", message="m")),
            False,
        ),
        (
            "runtime error",
            evidence(
                out(file=None, sha256=None, decoded=False, missing=True),
                failure=Failure(phase="runtime", message="boom", node_id="3"),
            ),
            False,
        ),
        (
            "decoded output but a failure phase was recorded",
            evidence(out(), failure=Failure(phase="mcp", message="late")),
            False,
        ),
        (
            "output missing",
            evidence(out(file=None, sha256=None, decoded=False, missing=True)),
            False,
        ),
        ("output undecodable", evidence(out(decoded=False, error="truncated")), False),
        ("no expected outputs at all", evidence(), False),
    ],
)
def test_comparable_output_for_each_branch(label: str, run: RunEvidence, expected: bool) -> None:
    assert run.comparable is expected, label
