"""One run's directory under the output root, and the atomic status and manifest files in it.

Layout version 1:

    <output_root>/evaluations/<run_id>/status.json
                                      /manifest.json
                                      /logs.txt
                                      /trust_audit.jsonl   (analyst calls)
                                      /analysis/<group>.json
                                      /outputs/replica-<r>/<node_id>-<output_index>/<file>
"""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_record import Failure, ResultsManifest, RunState, RunStatus

EVALUATIONS_DIR = "evaluations"
STATUS_FILE = "status.json"
MANIFEST_FILE = "manifest.json"
LOGS_FILE = "logs.txt"
AUDIT_FILE = "trust_audit.jsonl"
ANALYSIS_DIR = "analysis"
_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _replace_atomically(target: Path, record: BaseModel) -> None:
    """Serialize first, then rename a complete temporary file over `target`."""
    text = record.model_dump_json(indent=2)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def append_audit(directory: Path, *, role: str, endpoint: str, tier: str, outcome: str) -> None:
    """Append one model call's line to the directory's trust audit: role, endpoint, tier and
    outcome, nothing from a prompt or an output, and no key."""
    record = {"role": role, "endpoint": endpoint, "endpoint_tier": tier, "outcome": outcome}
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / AUDIT_FILE).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def evidence_ref(run_dir: Path, output_root: Path | None) -> str:
    """`evaluations/<run_id>` when `run_dir` is `<output_root>/evaluations/<run_id>`, else its
    absolute path."""
    if output_root is not None and run_dir.parent == output_root / EVALUATIONS_DIR:
        return f"{EVALUATIONS_DIR}/{run_dir.name}"
    return str(run_dir.absolute())


def validate_run_id(candidate: str) -> str:
    """`candidate` when it is 1 to 64 characters of letters, digits, `.`, `_` and `-` starting
    with a letter or digit; otherwise raises `invalid_run_id`."""
    if _RUN_ID.fullmatch(candidate) is None:
        raise ComfyOptError(
            "invalid_run_id",
            "A run id is 1 to 64 characters of letters, digits, '.', '_' and '-', "
            "starting with a letter or digit.",
            {"run_id": candidate},
        )
    return candidate


def mint_run_id(now: datetime | None = None) -> str:
    """A fresh id that passes `validate_run_id`, sorts by time and differs on every call."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"


class RunDirectory:
    """A run's directory. Creating one claims the id; opening one resumes an existing run."""

    path: Path
    run_id: str

    def __init__(self, path: Path) -> None:
        self.path = path
        self.run_id = path.name

    @classmethod
    def create(cls, output_root: Path, run_id: str) -> RunDirectory:
        """Claim `run_id` atomically and write a `running` status. An id already claimed raises
        `run_id_reused`; a malformed one raises `invalid_run_id`. Nothing is overwritten."""
        validate_run_id(run_id)
        parent = output_root / EVALUATIONS_DIR
        parent.mkdir(parents=True, exist_ok=True)
        path = parent / run_id
        try:
            path.mkdir()
        except FileExistsError as error:
            raise ComfyOptError(
                "run_id_reused", f"Run id {run_id!r} is already in use.", {"run_id": run_id}
            ) from error
        run = cls(path)
        now = _now()
        _replace_atomically(
            path / STATUS_FILE,
            RunStatus(run_id=run_id, state="running", started_at=now, updated_at=now),
        )
        return run

    @classmethod
    def claim(cls, path: Path) -> RunDirectory:
        """Claim the supplied directory by creating `status.json` exclusively. The directory may
        already hold other files and is created when absent. A directory whose run was started
        raises `run_id_reused`; a name that is not a run id raises `invalid_run_id` before
        anything is written."""
        run_id = validate_run_id(path.name)
        path.mkdir(parents=True, exist_ok=True)
        now = _now()
        status = RunStatus(run_id=run_id, state="running", started_at=now, updated_at=now)
        try:
            with (path / STATUS_FILE).open("x", encoding="utf-8") as file:
                file.write(status.model_dump_json(indent=2))
        except FileExistsError as error:
            raise ComfyOptError(
                "run_id_reused", f"Run id {run_id!r} is already in use.", {"run_id": run_id}
            ) from error
        return cls(path)

    @classmethod
    def open(cls, path: Path) -> RunDirectory:
        return cls(path)

    def write_status(self, state: RunState, failure: Failure | None = None) -> RunStatus:
        """Atomically replace `status.json`, keeping the original `started_at`."""
        status = RunStatus(
            run_id=self.run_id,
            state=state,
            started_at=self.read_status().started_at,
            updated_at=_now(),
            failure=failure,
        )
        _replace_atomically(self.path / STATUS_FILE, status)
        return status

    def read_status(self) -> RunStatus:
        return RunStatus.model_validate_json((self.path / STATUS_FILE).read_text("utf-8"))

    def output_dir(self, replica_index: int, node_id: str, output_index: int) -> Path:
        """The (created) directory that retains one output slot's file."""
        directory = self.path / "outputs" / f"replica-{replica_index}" / f"{node_id}-{output_index}"
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def write_logs(self, text: str) -> str:
        """Retain the captured log lines; the file name relative to the run directory."""
        (self.path / LOGS_FILE).write_text(text, encoding="utf-8")
        return LOGS_FILE

    def write_analysis(self, group: int, critique: BaseModel) -> str:
        """Retain one dedupe group's critique; the file name relative to the run directory."""
        name = f"{ANALYSIS_DIR}/{group}.json"
        (self.path / ANALYSIS_DIR).mkdir(exist_ok=True)
        _replace_atomically(self.path / name, critique)
        return name

    def write_manifest(self, manifest: ResultsManifest) -> None:
        """Atomically replace `manifest.json`."""
        _replace_atomically(self.path / MANIFEST_FILE, manifest)
