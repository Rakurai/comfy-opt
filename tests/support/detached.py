"""A detached candidate of a project, as the engine creates one.

`detached` plays the engine: it creates a detached checkout of the project's version with the
installed Git lifecycle and discards it afterwards. The functions below call the platform's own
operations: `write_literal` writes edits offline, `prepare` reads the bound images the checkout
lacks from the original project, and `plan` and `present` judge the checkout as the registered
platform does when it prepares and when it is about to submit.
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
from comfy_opt.domain_prepare import Plan, plan_candidate
from comfy_opt.domain_run import Approved, refusal
from tests.support.targets import git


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


def plan(checkout: Path, source: CatalogSource, project: Path, **kwargs: Any) -> Plan:
    """What the platform reports about `checkout` against its own base, and stages for a run."""
    base = git(project, "rev-parse", "HEAD")
    return plan_candidate(
        checkout,
        source,
        project=project,
        base=kwargs.pop("base", base),
        platform_policy=kwargs.pop("platform_policy", None),
        configured_replicas=kwargs.pop("replicas", 1),
    )


def approval_of(prepared: Plan) -> Approved:
    """What a caller who read `prepared` would approve: exactly that and nothing wider."""
    return Approved(
        facts=prepared.facts,
        inputs={r.slot: r.sha256 for r in prepared.staged.references},
        settings=prepared.settings,
        seed=prepared.seed,
        submissions=prepared.submissions,
        replicas=prepared.replicas,
        outputs=prepared.outputs,
    )


class Refused(Exception):  # noqa: N818 -- a refusal, not an error: nothing was submitted
    """The platform would not submit: `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def present(
    checkout: Path, source: CatalogSource, approved: Approved, project: Path, **kwargs: Any
) -> Plan:
    """The execution the platform would stage for `checkout` now, or `Refused` unless it is what
    `approved` covers. Nothing is uploaded or submitted either way."""
    now = plan(checkout, source, project, **kwargs)
    reason = refusal(now, approved)
    if reason is not None:
        raise Refused(reason)
    return now
