"""What Optimus advertised as the evidence of each attempt, read back from the leaves themselves.

The engine writes `.clo-attempt.json` into an attempt's output leaf when the execution ends, with
the sha256 of every file the leaf then held. Whatever happens afterwards (a measurement, a rescore,
a reopen) must leave each of those files exactly as digested.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

RECORD = ".clo-attempt.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(project: Path) -> list[Path]:
    """Every attempt record under the project's retained output."""
    return sorted((project / "clo" / "output").rglob(RECORD))


def advertised(project: Path) -> dict[str, str | None]:
    """Each file an attempt record names, relative to the project, with the digest it recorded."""
    found: dict[str, str | None] = {}
    for record in records(project):
        document = json.loads(record.read_text())
        for entry in document["attempt"]["files"]:
            found[entry["path"]] = entry["sha256"]
    return found


def drifted(
    project: Path, digests: dict[str, str | None] | None = None
) -> dict[str, str | None]:
    """The files of `digests` (by default every one a search's attempt records name) that no
    longer hold their digest, each with what it holds now."""
    digests = advertised(project) if digests is None else digests
    return {
        path: (sha256(project / path) if (project / path).is_file() else None)
        for path, digest in digests.items()
        if not (project / path).is_file() or sha256(project / path) != digest
    }
