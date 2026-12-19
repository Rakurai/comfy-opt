"""Helpers for tests that hand the adapter a proposed workflow edit the way optimus does.

Optimus gives `check` the unified diff of the candidate against the measured parent and a
`CheckContext` whose policy is the run's working snapshot. A parent is a commit of the target; the
candidate is the worktree's uncommitted edit, so the diff is real `git diff` output.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from tests.support.adapter import optimus_context
from tests.support.checks import set_policy
from tests.support.targets import commit_all, git


def freeze(target: Path, *entries: tuple[str, str]) -> None:
    """Freeze (node id, key) pairs in the target's committed policy."""
    set_policy(target, frozen=[{"node_id": n, "key": k} for n, k in entries])


def commit_parent(target: Path) -> str:
    """Commit the target's files as the measured parent; return its revision."""
    if git(target, "status", "--porcelain"):  # an unchanged target is already its own parent
        commit_all(target)
    return git(target, "rev-parse", "HEAD")


def diff_from_parent(target: Path) -> str:
    """The candidate as optimus's Check sees it: the worktree against the parent commit."""
    done = subprocess.run(
        ["git", "-C", str(target), "diff", "HEAD"], capture_output=True, text=True, check=True
    )
    assert done.stdout, "the candidate must differ from its parent"
    return done.stdout


def check_context(target: Path, *, platform_policy: Mapping[str, Any] | None = None) -> Any:
    """The context optimus builds for a candidate of `target`.

    `platform_policy` replaces the policy's platform block, which is how a run's working policy
    snapshot can differ from the policy committed in the target.
    """
    from clo.models.conversation import CheckContext

    context = optimus_context(target)
    policy = context.policy
    if platform_policy is not None:
        policy = policy.model_copy(update={"platform_policy": dict(platform_policy)})
    return CheckContext(
        worktree_path=target,
        manifest=context.manifest,
        policy=policy,
        run_id="run-1",
        experiment_id="exp-001",
        attempt=1,
    )


def objections(
    target: Path, *, platform_policy: Mapping[str, Any] | None = None
) -> list[str]:
    """The messages the adapter returns for the target's current uncommitted edit."""
    from tests.support.adapter import make_adapter

    found = make_adapter().check(
        diff_from_parent(target), check_context(target, platform_policy=platform_policy)
    )
    return [objection.message for objection in found]


def mentions(messages: Iterable[str], *needles: str) -> list[str]:
    """The messages that name every needle."""
    return [m for m in messages if all(n in m for n in needles)]
