"""Read a finished run as the input of a re-score.

Every decoded output is read, checked against its recorded digest and decoded before a run is
claimed, so a missing, moved or corrupt image fails early. The bytes returned are the bytes the new
run receives. Imports no optimus code and no ComfyUI client.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image
from pydantic import ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import MANIFEST_FILE
from comfy_opt.core.run_record import OutputResult, ResultsManifest


@dataclass(frozen=True)
class VerifiedOutput:
    """One decoded output whose retained file was read, hashed and decoded. `file` is relative to
    the run directory; `data` is the bytes that were
    verified."""

    replica_index: int
    node_id: str
    output_index: int
    file: str
    sha256: str
    width: int
    height: int
    data: bytes


@dataclass(frozen=True)
class VerifiedSource:
    """A source run's manifest and the verified bytes of each decoded output, in manifest order."""

    manifest: ResultsManifest
    outputs: tuple[VerifiedOutput, ...]

    def verified(self, replica_index: int, output: OutputResult) -> VerifiedOutput | None:
        """The verified bytes of `output`, or `None` when it did not decode."""
        identity = output.identity
        key = (replica_index, identity.node_id, identity.output_index)
        for candidate in self.outputs:
            if (candidate.replica_index, candidate.node_id, candidate.output_index) == key:
                return candidate
        return None


def read_source_run(directory: Path) -> VerifiedSource:
    """The source run in `directory` with every decoded output verified.

    Raises `source_run_unreadable` for a directory or manifest that cannot be read or an output
    that is missing, changed or not an image (details `slot` and `reason`), and
    `source_run_no_outputs` when nothing decoded.
    """
    manifest = _read_manifest(directory)
    verified = [
        _verify(directory, replica.replica_index, output)
        for replica in manifest.replicas
        for output in replica.outputs
        if output.decoded
    ]
    if not verified:
        raise ComfyOptError(
            "source_run_no_outputs",
            "The source run has no decoded output to score.",
            {"source_run": str(directory)},
        )
    return VerifiedSource(manifest=manifest, outputs=tuple(verified))


def _unreadable(directory: Path, reason: str) -> ComfyOptError:
    return ComfyOptError(
        "source_run_unreadable",
        f"The source run cannot be read: {reason}.",
        {"source_run": str(directory), "reason": reason},
    )


def _read_manifest(directory: Path) -> ResultsManifest:
    try:
        return ResultsManifest.model_validate_json((directory / MANIFEST_FILE).read_bytes())
    except OSError as error:
        raise _unreadable(directory, "no manifest") from error
    except ValidationError as error:
        raise _unreadable(directory, "manifest is not a results manifest") from error


def _verify(directory: Path, replica_index: int, output: OutputResult) -> VerifiedOutput:
    identity = output.identity
    slot = f"replica-{replica_index}/{identity.node_id}-{identity.output_index}"

    def unusable(reason: str) -> ComfyOptError:
        return ComfyOptError(
            "source_run_unreadable",
            f"The source run's output {slot} cannot be scored: {reason}.",
            {"slot": slot, "reason": reason},
        )

    if output.file is None or output.sha256 is None:
        raise unusable("no file or digest recorded")
    root = directory.resolve()
    path = (root / output.file).resolve()
    if not path.is_relative_to(root):
        raise unusable("file is outside the run directory")
    try:
        data = path.read_bytes()
    except OSError as error:
        raise unusable("file missing or unreadable") from error
    if hashlib.sha256(data).hexdigest() != output.sha256:
        raise unusable("file changed since the run")
    try:
        with Image.open(BytesIO(data)) as image:
            image.load()
            width, height = image.size
    except Exception as error:  # noqa: BLE001 - Pillow raises many types for bad content
        raise unusable("not an image") from error
    return VerifiedOutput(
        replica_index=replica_index,
        node_id=identity.node_id,
        output_index=identity.output_index,
        file=path.relative_to(root).as_posix(),
        sha256=output.sha256,
        width=width,
        height=height,
        data=data,
    )
