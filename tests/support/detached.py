"""A detached candidate of a project, as the engine creates one.

`detached` plays the engine: it creates a detached checkout of the project's version with the
installed Git lifecycle and discards it afterwards. The functions below call the engine's own
operations: `write_literal` writes edits offline, and `prepare` and `present` read the bound images
the checkout lacks from the original project.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from clo.core.git_ops import worktree_context

from comfy_opt import control_files
from comfy_opt.change import Prepared, prepare_materialization
from comfy_opt.core.catalog import CatalogSource
from comfy_opt.directed_run import Approval, Materialized, materialize


@contextmanager
def detached(project: Path, start: str = "HEAD") -> Iterator[Path]:
    """A detached checkout of `project` at `start`, discarded when the block ends."""
    with worktree_context(project, start, f"candidate-{uuid.uuid4().hex[:8]}") as checkout:
        yield checkout


def write_literal(checkout: Path, **request: Any) -> tuple[str, ...]:
    """The objections to `request`'s edits; none means the checkout's files now hold them."""
    return control_files.write_change(checkout, **request)


def prepare(
    checkout: Path, source: CatalogSource, project: Path | None, **request: Any
) -> Prepared:
    """Prepare `checkout` against its own base, reading the bound images it lacks from `project`
    (`None` is a caller with no original project)."""
    return prepare_materialization(checkout, source, project=project, **request)


def present(
    checkout: Path, source: CatalogSource, approval: Approval | None, project: Path, **terms: Any
) -> Materialized:
    """`materialize` for a detached `checkout` whose images are read from `project`."""
    return materialize(checkout, source, approval, project=project, **terms)
