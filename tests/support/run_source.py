"""A scriptable stand-in for the facade, as the runner uses it.

It answers from memory, records what it was asked in order, and writes real image bytes where
a fetch asks. Faults are injected as exceptions on the named call.

The log it holds is a buffer that starts as `log_before` and gains `logs`, the lines a run
writes, at each submission, so a runner that windows the capture sees exactly `logs`.
`logs=None` models a server that cannot give the log once a run has been submitted, and
`log_before=None` one that cannot give it before.

A run may be submitted several times, once per seed replica. `outcomes` and `outputs_by_run`
script the n-th submission (0-based) and fall back to `outcome` and `outputs` past their end;
`fault_at` raises on the n-th use (1-based) of a call. The node catalog it answers from is
`catalog` (the text-to-image nodes by default); it is not listed in `calls`, so a run's call
order is unchanged by whether the runner reads it.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from comfy_opt.comfy_client import OutputRef, RunOutcome
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.models import InstalledModels
from tests.support.catalogs import t2i_catalog
from tests.support.models import sd15_installed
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
        outcomes: Sequence[RunOutcome] | None = None,
        outputs_by_run: Sequence[Mapping[str, tuple[str, ...]]] | None = None,
        fault_at: Mapping[str, tuple[int, Exception]] | None = None,
        catalog: NodeCatalog | None = None,
        models: InstalledModels | None = None,
    ) -> None:
        self.outputs = {"9": ("ComfyUI_00001_.png",)} if outputs is None else dict(outputs)
        self.file_bytes = dict(file_bytes or {})
        self.outcome = outcome or RunOutcome(prompt_id, "success")
        self.log_text = logs
        self._buffer = log_before
        self.prompt_id = prompt_id
        self.faults = dict(faults or {})
        self.outcomes = list(outcomes or [])
        self.outputs_by_run = [dict(run) for run in outputs_by_run or []]
        self.fault_at = dict(fault_at or {})
        self.catalog = catalog if catalog is not None else t2i_catalog()
        self.models = models if models is not None else sd15_installed()
        self.catalog_requests: list[frozenset[str]] = []
        self.calls: list[str] = []
        self.submitted: list[dict[str, Any]] = []
        self.uploads: list[tuple[Path, str]] = []
        self.timeouts: list[float] = []

    def _enter(self, call: str) -> None:
        self.calls.append(call)
        scheduled = self.fault_at.get(call)
        if scheduled is not None and self.calls.count(call) == scheduled[0]:
            raise scheduled[1]
        fault = self.faults.get(call)
        if fault is not None:
            raise fault

    def _scripted[T](self, script: Sequence[T], fallback: T) -> T:
        index = len(self.submitted) - 1
        return script[index] if 0 <= index < len(script) else fallback

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        scheduled = self.fault_at.get("node_catalog")
        fault = self.faults.get("node_catalog")
        self.catalog_requests.append(frozenset(class_types))
        if scheduled is not None and len(self.catalog_requests) == scheduled[0]:
            raise scheduled[1]
        if fault is not None:
            raise fault
        return NodeCatalog(
            nodes={t: s for t, s in self.catalog.nodes.items() if t in class_types}
        )

    def check_reachable(self) -> None:
        self._enter("check_reachable")

    def installed_models(self) -> InstalledModels:
        return self.models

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
        return self._scripted(self.outcomes, self.outcome)

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]:
        self._enter("run_outputs")
        return tuple(
            OutputRef(node_id=node_id, kind="images", subfolder="", filename=name, type="output")
            for node_id, names in self._scripted(self.outputs_by_run, self.outputs).items()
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
