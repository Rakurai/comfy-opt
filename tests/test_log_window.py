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
from comfy_opt.runner import run_evaluation
from tests.support.checks import fresh_target
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")


def go(tmp_path: Path, source: FakeRunSource) -> tuple[RunEvidence, Path]:
    target = fresh_target(tmp_path)
    run = RunDirectory.create(tmp_path / "root", "r1")
    return run_evaluation(target, source, run, replicas=1), run.path


def test_a_log_read_that_fails_before_the_run_does_not_fail_the_run(tmp_path: Path) -> None:
    broken = FakeRunSource(faults={"logs": ComfyOptError("comfy_response_unrecognized", "x")})

    evidence, _ = go(tmp_path, broken)

    assert evidence.logs is None
    assert evidence.failure is None
    assert evidence.comparable is True
