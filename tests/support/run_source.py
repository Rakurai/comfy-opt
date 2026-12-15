"""A scriptable stand-in for the facade, as the runner uses it.

It answers from memory, records what it was asked in order, and writes real image bytes where
a fetch asks. Faults are injected as exceptions on the named call.

The log it holds is a buffer that starts as `log_before` and gains `logs`, the lines a run
writes, at each submission, so a runner that windows the capture sees exactly `logs`.
`logs=None` models a server that cannot give the log once a run has been submitted, and
`log_before=None` one that cannot give it before.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from comfy_opt.comfy_client import OutputRef, RunOutcome
from tests.support.png import png_bytes

LOG_BEFORE = (
    "2026-12-14T09:00:00.000001 - got prompt\n"
    "2026-12-14T09:00:00.000002 - Prompt executed in 0.4 seconds"
)


class FakeRunSource:
    def __init__(
        self,
        *,
        outputs: Mapping[str, tuple[str, ...]] | None = None,
        file_bytes: Mapping[str, bytes] | None = None,
        outcome: RunOutcome | None = None,
        logs: str | None = "got prompt\nPrompt executed in 1.2 seconds",
        log_before: str | None = LOG_BEFORE,
        prompt_id: str = "prompt-1",
        faults: Mapping[str, Exception] | None = None,
    ) -> None:
        self.outputs = {"9": ("ComfyUI_00001_.png",)} if outputs is None else dict(outputs)
        self.file_bytes = dict(file_bytes or {})
        self.outcome = outcome or RunOutcome(prompt_id, "success")
        self.log_text = logs
        self._buffer = log_before
        self.prompt_id = prompt_id
        self.faults = dict(faults or {})
        self.calls: list[str] = []
        self.submitted: list[dict[str, Any]] = []
        self.uploads: list[tuple[Path, str]] = []
        self.timeouts: list[float] = []

    def _enter(self, call: str) -> None:
        self.calls.append(call)
        fault = self.faults.get(call)
        if fault is not None:
            raise fault

    def check_reachable(self) -> None:
        self._enter("check_reachable")

    def upload_reference(self, source: Path, name: str) -> str:
        self._enter("upload_reference")
        self.uploads.append((source, name))
        return f"stored-{name}"

    def submit(self, graph: Mapping[str, Any]) -> str:
        self._enter("submit")
        self.submitted.append(dict(graph))
        if self.log_text and self._buffer is not None:
            self._buffer = "\n".join(part for part in (self._buffer, self.log_text) if part)
        return self.prompt_id

    def await_completion(self, prompt_id: str, *, timeout_s: float = 600.0) -> RunOutcome:
        self._enter("await_completion")
        self.timeouts.append(timeout_s)
        return self.outcome

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]:
        self._enter("run_outputs")
        return tuple(
            OutputRef(node_id=node_id, kind="images", subfolder="", filename=name, type="output")
            for node_id, names in self.outputs.items()
            for name in names
        )

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        self._enter("fetch_output")
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / ref.filename
        path.write_bytes(self.file_bytes.get(ref.filename, png_bytes()))
        return path

    def logs(self, max_lines: int = 2000) -> str | None:
        self._enter("logs")
        return None if self.submitted and self.log_text is None else self._buffer

    def count(self, call: str) -> int:
        return self.calls.count(call)
