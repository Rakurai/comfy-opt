"""What a platform checks before it submits an approved execution and what it reports afterwards.

`refusal` and `seed_refusal` compare what this execution would submit with what the caller
approved, so a version, an image or a seed that moved since the review is refused before anything
is uploaded. `report` states how an execution ended from its journal and evidence: one receipt per
replica, the realized seeds, every expected output slot (a gap has no file, and carries the
terminal reason when one is known) and the retained files. A settled batch with usable output and
explained gaps is `partial`. Like `domain_prepare`, it is free of the engine's types: the
adapter, the only module that imports them, converts.

The engine owns authorization (grant, scope, targets, input drift) and settles the report itself.
Nothing here widens or repeats that: the checks are the platform's own, on the graph, the image
bytes and the seed policy it is about to submit.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from comfy_opt.core.locations import node_location
from comfy_opt.core.released_feedback import describe_runtime_gap
from comfy_opt.core.run_record import (
    UNFINISHED_CODE,
    OutputEvidence,
    Receipt,
    ReplicaEvidence,
    RunEvidence,
)
from comfy_opt.core.seeds import SeedPlan
from comfy_opt.domain_prepare import Plan, SeedPolicy

type Outcome = Literal["succeeded", "partial", "failed", "uncertain"]
type ReceiptKind = Literal["accepted", "rejected", "unknown"]


@dataclass(frozen=True)
class Approved:
    """What the caller approved for this execution, as plain values."""

    facts: Mapping[str, Any]
    inputs: Mapping[str, str]
    """Each bound slot to the sha256 of the image the caller reviewed."""
    settings: Mapping[str, Any]
    seed: SeedPolicy
    submissions: int
    replicas: int
    outputs: int


@dataclass(frozen=True)
class Slot:
    slot: str
    replica: int
    file: str | None
    failure: str | None = None
    """Why the output will never exist, in a sentence safe to release; `None` for a slot with a
    file and for a gap nothing explains (a fetch that did not finish may still succeed)."""


@dataclass(frozen=True)
class Seed:
    replica: int
    location: str
    value: int


@dataclass(frozen=True)
class Report:
    outcome: Outcome
    settings: dict[str, Any]
    seed: SeedPolicy
    receipts: tuple[tuple[int, str | None, ReceiptKind], ...]
    seeds: tuple[Seed, ...]
    outputs: tuple[Slot, ...]
    files: tuple[str, ...]


def _typed(document: object) -> str:
    """`document` as JSON, in which `true`, `1` and `1.0` are three different values."""
    return json.dumps(document, sort_keys=True)


def _differing(
    held: Mapping[str, Any], approved: Mapping[str, Any], *, typed: bool = False
) -> set[str]:
    """The names at which two mappings differ, a missing name included."""
    same = _typed if typed else (lambda value: value)
    return {
        name
        for name in held.keys() | approved.keys()
        if name not in held or name not in approved or same(held[name]) != same(approved[name])
    }


def refusal(plan: Plan, approved: Approved) -> str | None:
    """Why this execution must not start, or `None`. The plan's own problems refuse first: they
    are what the platform could not run past."""
    if plan.problems:
        return " ".join(problem.message for problem in plan.problems)
    if plan.facts != approved.facts:
        return "The graph to submit is not the one that was prepared and approved."
    held = {reference.slot: reference.sha256 for reference in plan.staged.references}
    if held != dict(approved.inputs):
        slots = sorted(held.keys() ^ approved.inputs.keys() | _differing(held, approved.inputs))
        return f"The reference image of slot {', '.join(slots)} is not the approved one."
    if plan.seed != approved.seed:
        places = ", ".join(sorted(_differing(plan.seed, approved.seed)))
        return f"The seed policy at {places} is not the approved one."
    if _typed(plan.settings) != _typed(approved.settings):
        places = ", ".join(sorted(_differing(plan.settings, approved.settings, typed=True)))
        return f"The settings at {places} are not the approved ones."
    if (
        plan.submissions > approved.submissions
        or plan.replicas > approved.replicas
        or plan.outputs > approved.outputs
    ):
        return "The work this execution would do exceeds the approved work."
    return None


def seed_refusal(plan: SeedPlan, approved: Approved) -> str | None:
    """Why the seeds this execution would submit are not the approved policy, or `None`. A literal
    (zero included) must be realized exactly; a draw is any integer."""
    policy: SeedPolicy = {
        name: "draw" if resolution == "random" else plan.replicas[0][name]
        for name, resolution in plan.resolutions.items()
    }
    if policy != approved.seed:
        return "The seed policy this execution would use is not the approved one."
    if len(plan.replicas) > approved.replicas:
        return "The replicas this execution would run exceed the approved work."
    return None


def report(
    evidence: RunEvidence,
    receipts: tuple[Receipt, ...],
    *,
    replicas: int,
    expected: tuple[str, ...],
    settings: Mapping[str, Any],
    seed: SeedPolicy,
    run_dir: Path,
    root: Path,
) -> Report:
    """How the execution ended, for `replicas` replicas each filling the `expected` saver nodes
    under the `settings` and `seed` policy it ran with. `root` is what reported paths are
    relative to: the project for an assigned leaf, the run directory for a standalone run."""
    kinds: dict[str, ReceiptKind] = {
        "accepted": "accepted", "rejected": "rejected", "intent": "unknown", "unknown": "unknown",
    }  # fmt: skip
    by_replica = {replica.index: replica for replica in evidence.replicas}
    states = {receipt.replica: receipt.state for receipt in receipts}
    stopped_by = min((r.replica for r in receipts if r.state == "rejected"), default=None)
    outputs: list[Slot] = []
    seeds: list[Seed] = []
    for index in range(replicas):
        replica = by_replica.get(index)
        if replica is None:
            held = stopped_by is not None and index > stopped_by
            why = NOT_SUBMITTED if held else None
            outputs.extend(Slot(f"{node_location(node)}-0", index, None, why) for node in expected)
            continue
        seeds.extend(Seed(index, name, value) for name, value in replica.seeds.items())
        for output in replica.outputs:
            kept = None if output.file is None or output.missing else run_dir / output.file
            slot = f"{node_location(output.node_id)}-{output.output_index}"
            why = None if kept is not None else _gap_reason(replica, output, states.get(index))
            outputs.append(Slot(slot, index, None if kept is None else _relative(kept, root), why))
    return Report(
        outcome=outcome_of(replicas, evidence, receipts),
        settings=dict(settings),
        seed=dict(seed),
        receipts=tuple((r.replica, r.prompt_id, kinds[r.state]) for r in receipts),
        seeds=tuple(seeds),
        outputs=tuple(outputs),
        files=_files(run_dir, root),
    )


REJECTED = "the server rejected the submission"
NOT_SUBMITTED = "not submitted after an earlier submission was rejected"


def _gap_reason(replica: ReplicaEvidence, output: OutputEvidence, state: str | None) -> str | None:
    """Why an output without a file will never exist, or `None` when nothing says so: a rejected
    submission, a job that ended in a runtime error, or a finished job whose final listing holds
    no output for the saver. A lookup, listing or fetch that did not finish explains nothing."""
    if state == "rejected":
        return REJECTED
    failure = replica.failure
    if failure is not None and failure.phase == "runtime":
        return describe_runtime_gap(failure)
    if output.unlisted:
        return f"the finished job's final listing holds no output for node {output.node_id}"
    return None


def outcome_of(replicas: int, evidence: RunEvidence, receipts: tuple[Receipt, ...]) -> Outcome:
    """`uncertain` whenever a submission or a job's end cannot be established, because a retry
    could then duplicate work; `partial` for a batch in which every replica settled, at least one
    output decoded and every other output has an explicit terminal reason; `failed` for any other
    known failure, nothing submitted included."""
    if not receipts:
        return "failed"
    if any(r.state in ("intent", "unknown") or (r.state == "accepted" and not r.completed)
           for r in receipts):  # fmt: skip
        return "uncertain"
    failure = evidence.failure
    if failure is not None and (
        failure.phase in ("unreachable", "mcp") or failure.code == UNFINISHED_CODE
    ):
        return "uncertain"  # a journal that never settled is not a verdict
    kept = {r.index: r for r in evidence.replicas}
    whole = (
        failure is None
        and len(receipts) == replicas
        and len(kept) == replicas
        and all(r.failure is None for r in kept.values())
        and all(o.decoded and not o.missing for r in kept.values() for o in r.outputs)
    )
    if whole:
        return "succeeded"
    return "partial" if _partial(replicas, evidence, receipts) else "failed"


def _partial(replicas: int, evidence: RunEvidence, receipts: tuple[Receipt, ...]) -> bool:
    """Whether every replica has a receipt and has settled, at least one output decoded, and each
    output without a decoded image has an explicit terminal reason. Only a rejection of the last
    replica may stand beside the accepted ones: a rejection that stopped later replicas leaves
    them with no receipt."""
    failure = evidence.failure
    if failure is not None and not (failure.phase == "submit" and failure.code == "comfy_rejected"):
        return False
    states = {r.replica: r.state for r in receipts}
    kept = {r.index: r for r in evidence.replicas}
    if len(receipts) != replicas or len(kept) != replicas or set(states) != set(kept):
        return False
    slots = [(r, o) for r in kept.values() for o in r.outputs]
    gaps = [_gap_reason(r, o, states[r.index]) for r, o in slots if _is_gap(o)]
    decoded = any(o.decoded and not _is_gap(o) for _, o in slots)
    return decoded and bool(gaps) and all(why is not None for why in gaps)


def _is_gap(output: OutputEvidence) -> bool:
    """Whether no retained file stands for the output. A retained file that does not decode is
    evidence, not a gap: the evaluation records it as a failed render."""
    return output.file is None or output.missing


def _relative(path: Path, root: Path) -> str:
    return Path(os.path.relpath(path, root)).as_posix()


def _files(run_dir: Path, root: Path) -> tuple[str, ...]:
    """Every regular file the execution has left in its directory, as it is now."""
    found = (p for p in run_dir.rglob("*") if p.is_file() and not p.is_symlink())
    return tuple(sorted(_relative(path, root) for path in found))
