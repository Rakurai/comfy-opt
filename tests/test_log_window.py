"""R5b: the log capture is the window of one run, found by content around the submission.

The server returns the last 2000 lines of the ComfyUI process, each written
`<ISO local time> - <message>` with unprefixed continuation lines. The runner reads the tail just
before it submits and again after the run; the window is what follows the pre-run tail's final
block. No clock is compared. A tail the server cannot give leaves no window: `None`, never the
unwindowed lines of other work.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import RunEvidence
from comfy_opt.runner import ReplicaSettings, run_evaluation
from tests.support.checks import fresh_target
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")

ONE_REPLICA = ReplicaSettings(count=1, chain_seed=0, run_identity="evaluate")

T1 = "2026-12-14T09:00:01.000001 - "
T2 = "2026-12-14T09:00:02.000002 - "
T3 = "2026-12-14T09:00:03.000003 - "


def window(before: str | None, after: str | None) -> str | None:
    from comfy_opt.core.log_window import log_window

    return log_window(before, after)


def test_the_window_is_the_lines_written_after_the_pre_run_tail() -> None:
    before = f"{T1}old one\n{T2}old two"
    after = f"{before}\n{T3}got prompt\n{T3}executed"

    assert window(before, after) == f"{T3}got prompt\n{T3}executed"


def test_a_run_that_wrote_nothing_has_an_empty_window_not_an_absent_one() -> None:
    before = f"{T1}old one\n{T2}old two"

    assert window(before, before) == ""


def test_continuation_lines_of_the_last_pre_run_message_belong_to_that_message() -> None:
    before = f"{T1}old one\n{T2}Traceback:\n  File x\n    boom"
    after = f"{before}\n{T3}new"

    assert window(before, after) == f"{T3}new"


def test_a_repeated_continuation_line_does_not_move_the_start_of_the_window() -> None:
    before = f"{T1}old\n    ^^^^"
    after = f"{before}\n{T2}in the run\n    ^^^^"

    assert window(before, after) == f"{T2}in the run\n    ^^^^"


def test_an_empty_pre_run_tail_makes_the_whole_post_run_tail_the_window() -> None:
    assert window("", f"{T1}a\n{T2}b") == f"{T1}a\n{T2}b"


def test_a_pre_run_tail_that_rolled_out_of_the_cap_leaves_the_whole_post_run_tail() -> None:
    before = f"{T1}old one\n{T2}old two"
    after = f"{T3}only the run's own lines survive the cap"

    assert window(before, after) == after


@pytest.mark.parametrize(("before", "after"), [(None, f"{T1}a"), (f"{T1}a", None), (None, None)])
def test_a_tail_the_server_cannot_give_leaves_no_window(
    before: str | None, after: str | None
) -> None:
    assert window(before, after) is None


def go(tmp_path: Path, source: FakeRunSource) -> tuple[RunEvidence, Path]:
    target = fresh_target(tmp_path)
    run = RunDirectory.create(tmp_path / "root", "r1")
    return run_evaluation(target, source, run, ONE_REPLICA), run.path


def test_the_runner_records_and_retains_only_the_runs_own_lines(tmp_path: Path) -> None:
    source = FakeRunSource(logs=f"{T3}got prompt\n{T3}executed")

    evidence, run_dir = go(tmp_path, source)

    assert evidence.logs == f"{T3}got prompt\n{T3}executed"
    assert (run_dir / "logs.txt").read_text() == f"{T3}got prompt\n{T3}executed"


def test_the_runner_reads_the_tail_once_before_it_submits_and_once_after_the_run(
    tmp_path: Path,
) -> None:
    source = FakeRunSource()

    go(tmp_path, source)

    assert source.calls[:3] == ["check_reachable", "logs", "submit"]
    assert source.calls[-1] == "logs" and source.calls.count("logs") == 2


def test_a_server_that_cannot_give_the_tail_before_the_run_leaves_no_capture(
    tmp_path: Path,
) -> None:
    evidence, run_dir = go(tmp_path, FakeRunSource(log_before=None))

    assert evidence.logs is None
    assert not (run_dir / "logs.txt").exists()


def test_a_log_read_that_fails_before_the_run_does_not_fail_the_run(tmp_path: Path) -> None:
    broken = FakeRunSource(faults={"logs": ComfyOptError("comfy_response_unrecognized", "x")})

    evidence, _ = go(tmp_path, broken)

    assert evidence.logs is None
    assert evidence.failure is None
    assert evidence.comparable is True
