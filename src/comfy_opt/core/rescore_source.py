"""Read a finished run as the input of a re-score, trusting nothing the manifest says about disk.

`comfy-opt rescore` sends retained images to the analyst endpoint, so every decoded output is
checked here before a run is claimed or a request made. The bytes returned were read once, hashed
and decoded, and are the bytes the new run receives. An error names a slot and a fixed reason and
never echoes the manifest or a file. Imports no optimus code and no ComfyUI client.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
from pydantic import ValidationError

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import MANIFEST_FILE, validate_run_id
from comfy_opt.core.run_record import (
    LAYOUT_VERSION,
    OutputResult,
    ReplicaResult,
    ResultsManifest,
)

_SAFE_NODE = re.compile(r"[A-Za-z0-9_.:]{1,64}")


@dataclass(frozen=True)
class VerifiedOutput:
    """One decoded output whose retained file was read, hashed and decoded. `file` is relative to
    the run directory and has the shape the runner retains; `data` is the bytes that were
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

    Raises `source_run_unreadable` for a directory or manifest that cannot be read,
    `source_run_untrusted` (details `slot` and `reason`) for the first output the manifest does not
    vouch for, and `source_run_no_outputs` when nothing decoded.
    """
    manifest = _read_manifest(directory)
    root = directory.resolve()
    seen: set[tuple[int, str, int]] = set()
    seen_replicas: set[int] = set()
    verified: list[VerifiedOutput] = []
    for position, replica in enumerate(manifest.replicas):
        if replica.replica_index in seen_replicas:
            raise _untrusted(f"replica-{replica.replica_index}", "ambiguous_replica")
        seen_replicas.add(replica.replica_index)
        for output in replica.outputs:
            identity = output.identity
            slot = _slot(position, replica, output)
            key = (replica.replica_index, identity.node_id, identity.output_index)
            if key in seen:
                raise _untrusted(slot, "ambiguous_slot")
            seen.add(key)
            _check_identity(manifest, replica, output, slot)
            if output.decoded:
                verified.append(_verify(root, replica.replica_index, output, slot))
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


def _untrusted(slot: str, reason: str) -> ComfyOptError:
    return ComfyOptError(
        "source_run_untrusted",
        f"The source run's output {slot} cannot be trusted: {reason}.",
        {"slot": slot, "reason": reason},
    )


def _read_manifest(directory: Path) -> ResultsManifest:
    manifest_file = directory / MANIFEST_FILE
    if not directory.is_dir():
        raise _unreadable(directory, "not a directory")
    if not manifest_file.is_file():
        raise _unreadable(directory, "no manifest")
    try:
        document: Any = json.loads(manifest_file.read_bytes())
    except (OSError, ValueError) as error:
        raise _unreadable(directory, "manifest is not JSON") from error
    if not isinstance(document, dict):
        raise _unreadable(directory, "manifest is not a JSON object")
    if document.get("layout_version") != LAYOUT_VERSION:
        raise _unreadable(directory, "unsupported layout version")
    try:
        manifest = ResultsManifest.model_validate(document)
    except ValidationError as error:
        raise _unreadable(directory, "manifest is not a results manifest") from error
    try:
        validate_run_id(manifest.run_id)
    except ComfyOptError as error:
        raise _unreadable(directory, "manifest run id is malformed") from error
    return manifest


def _slot(position: int, replica: ReplicaResult, output: OutputResult) -> str:
    """The evaluator's slot label; a node id that is not plain text is not echoed."""
    identity = output.identity
    if _SAFE_NODE.fullmatch(identity.node_id) is None:
        return f"replica-{replica.replica_index}/output-{position}"
    return f"replica-{replica.replica_index}/{identity.node_id}-{identity.output_index}"


def _check_identity(
    manifest: ResultsManifest, replica: ReplicaResult, output: OutputResult, slot: str
) -> None:
    identity = output.identity
    if identity.replica_index != replica.replica_index:
        raise _untrusted(slot, "identity_replica_mismatch")
    try:
        validate_run_id(identity.run_id)
    except ComfyOptError as error:
        raise _untrusted(slot, "identity_run_id_malformed") from error
    if manifest.source_run is None and identity.run_id != manifest.run_id:
        raise _untrusted(slot, "identity_run_id_foreign")


def _verify(root: Path, replica_index: int, output: OutputResult, slot: str) -> VerifiedOutput:
    identity = output.identity
    if output.file is None or output.sha256 is None:
        raise _untrusted(slot, "no_file_or_hash")
    parts = output.file.split("/")
    slot_dir = f"{identity.node_id}-{identity.output_index}"
    expected = ("outputs", f"replica-{replica_index}", slot_dir)
    if (
        len(parts) != 4
        or tuple(parts[:3]) != expected
        or parts[3] in ("", ".", "..")
        or "\\" in parts[3]
        or "\0" in parts[3]
    ):
        raise _untrusted(slot, "unexpected_path")
    try:
        resolved = (root / output.file).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise _untrusted(slot, "file_missing") from error
    if resolved != root.joinpath(*parts) or not resolved.is_file():
        raise _untrusted(slot, "path_not_a_plain_retained_file")
    try:
        data = resolved.read_bytes()
    except OSError as error:
        raise _untrusted(slot, "file_unreadable") from error
    if hashlib.sha256(data).hexdigest() != output.sha256:
        raise _untrusted(slot, "bytes_changed")
    try:
        with Image.open(BytesIO(data)) as image:
            image.load()
            width, height = image.size
    except Exception as error:  # noqa: BLE001 - Pillow raises many types for bad content
        raise _untrusted(slot, "not_an_image") from error
    return VerifiedOutput(
        replica_index=replica_index,
        node_id=identity.node_id,
        output_index=identity.output_index,
        file=output.file,
        sha256=output.sha256,
        width=width,
        height=height,
        data=data,
    )
