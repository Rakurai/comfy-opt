"""The layout of one execution attempt's evidence directory.

Optimus assigns each attempt its own directory and never assigns one twice. The directory holds
`status.json`, replaced atomically as the attempt proceeds, and each retained output at
`outputs/sample-<index>/<node id>-<output index>/<file>`. An evidence reference names a stored
file by a relative forward-slash path, its media type and the `sha256:` digest of its bytes.
The layout changes additively.
"""

from __future__ import annotations

import hashlib
import io
import mimetypes
import os
import tempfile
from pathlib import Path, PurePosixPath
from typing import Literal

from clo.models.plugin import EvidenceReference
from PIL import Image
from pydantic import BaseModel, ConfigDict

from comfy_opt.core.errors import ComfyOptError

STATUS_FILE = "status.json"
OUTPUTS_DIR = "outputs"
DIGEST_PREFIX = "sha256:"
READABLE_MEDIA_TYPES = frozenset(
    {"image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"}
)

State = Literal["running", "complete", "failed"]
SlotStatus = Literal["missing", "decoded", "undecodable"]
Verdict = Literal["ok", "missing", "unreadable", "unsupported", "mismatched"]


class Upload(BaseModel):
    """A project image sent to ComfyUI for one node."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node_id: str
    image: str
    sha256: str
    uploaded_as: str


class Slot(BaseModel):
    """One expected output; `path` is the evidence path and is absent while the slot is missing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_id: str
    node_id: str
    output_index: int
    status: SlotStatus
    path: str | None = None


class SampleSeeds(BaseModel):
    """One submitted sample and the seed inputs it realized, keyed `"<node id>.<input>"`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sample_id: str
    index: int
    seeds: dict[str, int]


class StatusRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    state: State
    uploads: tuple[Upload, ...] = ()
    slots: tuple[Slot, ...] = ()
    samples: tuple[SampleSeeds, ...] = ()


def _write_atomically(target: Path, record: StatusRecord, *, exclusive: bool) -> None:
    """Put a complete temporary file at `target`: renamed over it, or with `exclusive` linked
    there so an existing `target` raises `FileExistsError` and is kept."""
    text = record.model_dump_json(indent=2)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        if exclusive:
            os.link(temporary, target)
        else:
            os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    Path(temporary).unlink(missing_ok=True)


def claim(evidence_dir: Path) -> StatusRecord:
    """Take the directory for one attempt by writing its `running` record.

    Raises `ComfyOptError` (`evidence_dir_reused`) when it already holds a status record; that
    record is left as it was.
    """
    evidence_dir.mkdir(parents=True, exist_ok=True)
    record = StatusRecord(state="running")
    try:
        _write_atomically(evidence_dir / STATUS_FILE, record, exclusive=True)
    except FileExistsError:
        raise ComfyOptError(
            "evidence_dir_reused",
            f"{evidence_dir} already holds a status record; an evidence directory is used once",
            {"evidence_dir": str(evidence_dir)},
        ) from None
    return record


def write_status(evidence_dir: Path, record: StatusRecord) -> None:
    """Replace the status record; a reader sees the previous record or this one, never part."""
    _write_atomically(evidence_dir / STATUS_FILE, record, exclusive=False)


def read_status(evidence_dir: Path) -> StatusRecord:
    return StatusRecord.model_validate_json((evidence_dir / STATUS_FILE).read_text("utf-8"))


def output_id(sample_index: int, node_id: str, output_index: int) -> str:
    return f"sample-{sample_index}/{node_id}-{output_index}"


def _media_type(data: bytes, filename: str) -> str:
    """The type the bytes declare, else the one the file name suggests."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            declared = Image.MIME.get(image.format or "")
        if declared:
            return declared
    except Exception:  # noqa: BLE001 - not an image Pillow recognizes
        pass
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def _invalid(message: str, **details: str) -> ComfyOptError:
    return ComfyOptError("internal_error", message, details)


def _segment(value: str, what: str) -> str:
    if not value or value in {".", ".."} or "/" in value or "\\" in value or "\0" in value:
        raise _invalid(f"{what} {value!r} is not a single path segment", value=value)
    return value


def store_output(
    evidence_dir: Path,
    sample_index: int,
    node_id: str,
    output_index: int,
    filename: str,
    data: bytes,
) -> EvidenceReference:
    """Write `data` at its place in the evidence directory and return its reference.

    A `node_id` or `filename` that is not one path segment is refused, so the stored file stays
    inside `outputs/`. An existing file is never overwritten.
    """
    directory = PurePosixPath(
        OUTPUTS_DIR,
        f"sample-{sample_index}",
        f"{_segment(node_id, 'node id')}-{output_index}",
    )
    relative = directory / _segment(filename, "output file name")
    target = evidence_dir.joinpath(*relative.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as file:
        file.write(data)
    return EvidenceReference(
        path=relative.as_posix(),
        media_type=_media_type(data, filename),
        digest=DIGEST_PREFIX + hashlib.sha256(data).hexdigest(),
    )


def _resolve(evidence_dir: Path, path: str) -> Path | None:
    """The file `path` names inside `evidence_dir`, or None when it is absolute, uses a
    backslash or `..`, or leads outside through a link."""
    relative = PurePosixPath(path)
    if not path or relative.is_absolute() or "\\" in path or ".." in relative.parts:
        return None
    root = evidence_dir.resolve()
    target = (root / relative).resolve()
    return target if target.is_relative_to(root) else None


def locate(evidence_dir: Path, path: str) -> Path | None:
    """The file an evidence path names inside `evidence_dir`, or None when the path is absolute,
    uses a backslash or `..`, or leads outside through a link. It need not exist."""
    return _resolve(evidence_dir, path)


def verify_reference(evidence_dir: Path, reference: EvidenceReference) -> Verdict:
    """Read the stored file back against its reference: `ok`, `missing` (no such file),
    `unreadable` (a path that leaves the directory, or a file that cannot be read),
    `unsupported` (a digest algorithm or media type this reader does not handle) or
    `mismatched` (the bytes no longer hash to the recorded digest)."""
    if not reference.digest.startswith(DIGEST_PREFIX) or (
        reference.media_type not in READABLE_MEDIA_TYPES
    ):
        return "unsupported"
    target = _resolve(evidence_dir, reference.path)
    if target is None:
        return "unreadable"
    try:
        data = target.read_bytes()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
    actual = DIGEST_PREFIX + hashlib.sha256(data).hexdigest()
    return "ok" if actual == reference.digest else "mismatched"
