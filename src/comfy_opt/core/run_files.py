"""One run's directory under the output root, and the atomic status and manifest files in it.

Layout version 1:

    <output_root>/evaluations/<run_id>/status.json
                                      /manifest.json
                                      /logs.txt
                                      /outputs/replica-<r>/<node_id>-<output_index>/<file>
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from comfy_opt.core.run_record import Failure, ResultsManifest, RunState, RunStatus

EVALUATIONS_DIR = "evaluations"
STATUS_FILE = "status.json"
MANIFEST_FILE = "manifest.json"
LOGS_FILE = "logs.txt"


def validate_run_id(candidate: str) -> str:
    """`candidate` when it is 1 to 64 characters of letters, digits, `.`, `_` and `-` starting
    with a letter or digit; otherwise raises `invalid_run_id`."""
    raise NotImplementedError


def mint_run_id(now: datetime | None = None) -> str:
    """A fresh id that passes `validate_run_id`, sorts by time and differs on every call."""
    raise NotImplementedError


class RunDirectory:
    """A run's directory. Creating one claims the id; opening one resumes an existing run."""

    path: Path
    run_id: str

    @classmethod
    def create(cls, output_root: Path, run_id: str) -> RunDirectory:
        """Claim `run_id` atomically and write a `running` status. An id already claimed raises
        `run_id_reused`; a malformed one raises `invalid_run_id`. Nothing is overwritten."""
        raise NotImplementedError

    @classmethod
    def open(cls, path: Path) -> RunDirectory:
        raise NotImplementedError

    def write_status(self, state: RunState, failure: Failure | None = None) -> RunStatus:
        """Atomically replace `status.json`, keeping the original `started_at`."""
        raise NotImplementedError

    def read_status(self) -> RunStatus:
        raise NotImplementedError

    def output_dir(self, replica_index: int, node_id: str, output_index: int) -> Path:
        """The (created) directory that retains one output slot's file."""
        raise NotImplementedError

    def write_logs(self, text: str) -> str:
        """Retain the captured log lines; the file name relative to the run directory."""
        raise NotImplementedError

    def write_manifest(self, manifest: ResultsManifest) -> None:
        """Atomically replace `manifest.json`."""
        raise NotImplementedError
