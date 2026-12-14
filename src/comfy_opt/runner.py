"""The plugin runner (ADR-0017): assemble, upload references, submit, wait, collect, record.

Emits raw evidence and interprets nothing. It never imports optimus; the adapter wraps its
`RunEvidence` as optimus's `RunnerOutput`.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from comfy_opt.comfy_client import OutputRef, RunOutcome
from comfy_opt.core.run_files import RunDirectory
from comfy_opt.core.run_record import RunEvidence

DEFAULT_RUN_TIMEOUT_S = 900.0
LOG_TAIL_LINES = 2000


class RunSource(Protocol):
    """What the runner asks of the ComfyUI facade."""

    def check_reachable(self) -> None: ...

    def upload_reference(self, source: Path, name: str) -> str: ...

    def submit(self, graph: Mapping[str, Any]) -> str: ...

    def await_completion(self, prompt_id: str, *, timeout_s: float = ...) -> RunOutcome: ...

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]: ...

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path: ...

    def logs(self, max_lines: int = ...) -> str | None: ...


def run_evaluation(
    target: Path,
    source: RunSource,
    run: RunDirectory,
    *,
    timeout_s: float = DEFAULT_RUN_TIMEOUT_S,
) -> RunEvidence:
    """Run `target`'s current state once on ComfyUI and return what happened.

    Order: assemble and plan references from the files (a local fault raises and marks the run
    failed), probe reachability (an unreachable ComfyUI raises `comfy_unreachable` before
    anything is submitted, status `failed`), upload references and wire them, hash and submit,
    wait, read the history, fetch and probe each expected output, then capture the log tail.
    From the probe on, a ComfyUI-side fault is returned as evidence with its phase and status
    `failed`; the status stays `running` on a clean run until the evaluator completes it.
    """
    raise NotImplementedError
