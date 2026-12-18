"""A detached candidate of a project, as the engine creates one, and the provisional names for
preparing it.

`detached` plays the engine: it creates a detached checkout of the project's version with the
installed Git lifecycle and discards it afterwards. The functions below are the only place that
names the slice's provisional interface, so a changed name is an edit to this file alone:

- `write_change(checkout, *, scope, platform_policy, edits)` writes the edits offline and returns
  the objections to them; it takes no catalog source, no `inputs` and no `base`.
- `project=` on `prepare_materialization` and `materialize` names the original project that holds
  the bound images a detached candidate lacks.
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
from comfy_opt.directed_run import Approval, Materialized, materialize


@contextmanager
def detached(project: Path, start: str = "HEAD") -> Iterator[Path]:
    """A detached checkout of `project` at `start`, discarded when the block ends."""
    with worktree_context(project, start, f"candidate-{uuid.uuid4().hex[:8]}") as checkout:
        yield checkout


def write_literal(checkout: Path, **request: Any) -> tuple[str, ...]:
    """The objections to `request`'s edits; none means the checkout's files now hold them."""
    write: Any = control_files.write_change
    objections: tuple[str, ...] = tuple(write(checkout, **request))
    return objections


def prepare(checkout: Path, source: Any, project: Path | None, **request: Any) -> Prepared:
    """Prepare `checkout` against its own base, reading the bound images it lacks from `project`
    (`None` is a caller with no original project)."""
    prepare_files: Any = prepare_materialization
    extra = {} if project is None else {"project": project}
    prepared: Prepared = prepare_files(checkout, source, **extra, **request)
    return prepared


def present(
    checkout: Path, source: Any, approval: Approval | None, project: Path, **terms: Any
) -> Materialized:
    """`materialize` for a detached `checkout` whose images are read from `project`."""
    gate: Any = materialize
    made: Materialized = gate(checkout, source, approval, project=project, **terms)
    return made
