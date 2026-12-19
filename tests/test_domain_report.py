"""How a settled execution is reported: partial only where every gap is explained and settled.

The cases build the journal's own records and read what `report` says of them, so the report is
checked on its own and not through the engine, which settles the claim again. A batch is partial
when every replica has a receipt and settled, one image decoded and each output with no file has
a terminal reason. A lookup, listing or fetch that did not finish explains nothing, and a
rejection that stopped later replicas leaves them with no receipt.
"""

from __future__ import annotations

from pathlib import Path

from comfy_opt.core.run_record import (
    Failure,
    OutputEvidence,
    Receipt,
    ReceiptState,
    ReplicaEvidence,
    RunEvidence,
)
from comfy_opt.domain_run import Report, report

SAVER = "9"
IMAGE = OutputEvidence(
    node_id=SAVER, output_index=0, file="kept.png", sha256="a" * 64, decoded=True
)
GAP = OutputEvidence(node_id=SAVER, output_index=0, missing=True)
RUNTIME = Failure(
    phase="runtime", code="OutOfMemoryError", message="PRIVATE-SERVER-TEXT", node_id="3"
)


def receipt(replica: int, state: ReceiptState = "accepted") -> Receipt:
    job = f"job-{replica}" if state == "accepted" else None
    return Receipt(
        replica=replica, graph_sha256="g", state=state, prompt_id=job,
        completed=state == "accepted",
    )  # fmt: skip


def replica(index: int, output: OutputEvidence, failure: Failure | None = None) -> ReplicaEvidence:
    return ReplicaEvidence(
        index=index, seeds={"3.seed": index}, outputs=(output,), failure=failure,
        prompt_id=f"job-{index}",
    )  # fmt: skip


def reported(
    planned: int,
    receipts: list[Receipt],
    replicas: list[ReplicaEvidence],
    failure: Failure | None = None,
    tmp_path: Path = Path("run"),
) -> Report:
    evidence = RunEvidence(
        run_id="run", run_dir=str(tmp_path), graph_sha256=None, prompt_id=None,
        replicas=tuple(replicas), references=(), failure=failure, logs=None,
    )  # fmt: skip
    return report(
        evidence, tuple(receipts), replicas=planned, expected=(SAVER,), settings={}, seed={},
        run_dir=tmp_path, root=tmp_path,
    )  # fmt: skip


def failures(account: Report) -> dict[int, str | None]:
    return {slot.replica: slot.failure for slot in account.outputs}


def test_a_job_that_ended_in_a_runtime_error_explains_its_gap_without_the_server_text(
    tmp_path: Path,
) -> None:
    account = reported(
        2, [receipt(0), receipt(1)], [replica(0, IMAGE), replica(1, GAP, RUNTIME)], None, tmp_path
    )

    assert account.outcome == "partial"
    why = failures(account)[1]
    assert why is not None and "node 3" in why and "OutOfMemoryError" in why
    assert "PRIVATE-SERVER-TEXT" not in why and failures(account)[0] is None


def test_a_saver_the_final_listing_lacks_is_named_where_a_fetch_that_did_not_finish_is_not(
    tmp_path: Path,
) -> None:
    unlisted = OutputEvidence(node_id=SAVER, output_index=0, missing=True, unlisted=True)
    unfetched = OutputEvidence(node_id=SAVER, output_index=0, missing=True, error="dropped")

    terminal = reported(
        2, [receipt(0), receipt(1)], [replica(0, IMAGE), replica(1, unlisted)], None, tmp_path
    )
    open_ended = reported(
        2, [receipt(0), receipt(1)], [replica(0, IMAGE), replica(1, unfetched)], None, tmp_path
    )

    assert terminal.outcome == "partial" and "node 9" in str(failures(terminal)[1])
    assert open_ended.outcome == "failed" and failures(open_ended)[1] is None


def test_a_batch_with_no_usable_image_is_never_partial(tmp_path: Path) -> None:
    account = reported(
        2, [receipt(0), receipt(1)], [replica(0, GAP, RUNTIME), replica(1, GAP, RUNTIME)],
        RUNTIME, tmp_path,
    )  # fmt: skip

    assert account.outcome == "failed"


def test_a_job_whose_end_is_unknown_keeps_the_batch_uncertain_beside_a_known_failure(
    tmp_path: Path,
) -> None:
    pending = receipt(1).model_copy(update={"completed": False})

    account = reported(
        2, [receipt(0), pending], [replica(0, GAP, RUNTIME), replica(1, GAP)], None, tmp_path
    )

    assert account.outcome == "uncertain"


def test_two_planned_and_both_settled_with_the_second_rejected_is_partial(tmp_path: Path) -> None:
    rejection = Failure(phase="submit", code="comfy_rejected", message="PRIVATE-SERVER-TEXT")

    refused = replica(1, GAP, rejection).model_copy(update={"prompt_id": None})

    account = reported(
        2, [receipt(0), receipt(1, "rejected")], [replica(0, IMAGE), refused], None, tmp_path
    )

    assert account.outcome == "partial"
    assert account.receipts == ((0, "job-0", "accepted"), (1, None, "rejected"))
    assert failures(account) == {0: None, 1: "the server rejected the submission"}


def test_four_planned_and_stopped_by_the_second_rejection_is_failed_with_two_receipts_only(
    tmp_path: Path,
) -> None:
    rejection = Failure(phase="submit", code="comfy_rejected", message="PRIVATE-SERVER-TEXT")

    account = reported(
        4, [receipt(0), receipt(1, "rejected")], [replica(0, IMAGE), replica(1, GAP)], rejection,
        tmp_path,
    )  # fmt: skip

    assert account.outcome == "failed"
    assert account.receipts == ((0, "job-0", "accepted"), (1, None, "rejected"))  # none invented
    assert [s.replica for s in account.outputs] == [0, 1, 2, 3]  # every planned slot is kept
    assert failures(account) == {
        0: None,
        1: "the server rejected the submission",
        2: "not submitted after an earlier submission was rejected",
        3: "not submitted after an earlier submission was rejected",
    }
    assert all(s.file is None for s in account.outputs[1:])
