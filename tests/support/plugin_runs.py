"""A fake facade for the slice 234 tests: distinct prompt ids, jobs that can be stopped, and
waits that lapse or block.

It extends `FakeRunSource`, so it answers everything that fake does. The n-th submission (1-based)
is `prompt-<n>`. `lapses` names the submissions whose wait lapses: the fake records the timeout it
was given and raises `run_timeout`, as the facade does. `blocking` names prompts whose wait does
not return until the job is stopped (`interrupt`, or `release`), then ends in an error that
names no node, as a ComfyUI that was interrupted answers. `dequeue` and `interrupt` record the
stop in `stops` and raise `stop_fault` when one is set.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection, Mapping
from typing import Any

from comfy_opt.comfy_client import RunOutcome
from comfy_opt.core.errors import ComfyOptError
from tests.support.run_source import FakeRunSource

WAIT_S = 10.0


class StoppableSource(FakeRunSource):
    def __init__(
        self,
        *,
        lapses: Collection[int] = (),
        blocking: Collection[str] = (),
        stop_fault: Exception | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.lapses = frozenset(lapses)
        self.blocking = frozenset(blocking)
        self.stop_fault = stop_fault
        self.stops: list[tuple[str, str]] = []
        self.entered: dict[str, threading.Event] = {}
        self._stopped: dict[str, threading.Event] = {}
        self._guard = threading.Lock()
        self._submissions = 0

    def submit(self, graph: Mapping[str, Any]) -> str:
        super().submit(graph)
        with self._guard:
            self._submissions += 1
            prompt_id = f"prompt-{self._submissions}"
            self.entered[prompt_id] = threading.Event()
            self._stopped[prompt_id] = threading.Event()
        return prompt_id

    def await_completion(self, prompt_id: str, *, timeout_s: float = 600.0) -> RunOutcome:
        number = int(prompt_id.removeprefix("prompt-"))
        if number in self.lapses:
            self.calls.append("await_completion")
            self.timeouts.append(timeout_s)
            raise ComfyOptError(
                "run_timeout",
                f"run {prompt_id!r} was not done within {timeout_s}s",
                {"prompt_id": prompt_id, "timeout_s": timeout_s},
            )
        outcome = super().await_completion(prompt_id, timeout_s=timeout_s)
        if prompt_id in self.blocking:
            self.entered[prompt_id].set()
            if not self._stopped[prompt_id].wait(WAIT_S):
                raise AssertionError(f"the wait for {prompt_id} was never stopped")
            return RunOutcome(prompt_id, "error")
        return outcome

    def release(self, prompt_id: str) -> None:
        self._stopped[prompt_id].set()

    def dequeue(self, prompt_id: str) -> bool:
        return self._stop("dequeue", prompt_id)

    def interrupt(self, prompt_id: str) -> bool:
        stopped = self._stop("interrupt", prompt_id)
        if prompt_id in self.blocking:
            self.release(prompt_id)
        return stopped

    def _stop(self, how: str, prompt_id: str) -> bool:
        self.stops.append((how, prompt_id))
        if self.stop_fault is not None:
            raise self.stop_fault
        return True


def wait_until(condition: Callable[[], bool], *, seconds: float = WAIT_S) -> None:
    """Return when `condition` holds; fail the test when it does not within `seconds`."""
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("the condition never held")
        time.sleep(0.01)
