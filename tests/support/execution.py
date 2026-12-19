"""A scripted ComfyUI service and a driver for rendering one reviewed change offline.

`ScriptedComfy` stands in for the server. It counts what it actually accepted, independently of
anything the code under test records, and can fail an enqueue or its acknowledgement the way a dead
process or a lost connection does. It is both the node-catalog source of a review and the
`RunSource` of a run, so one object plays the server for both.

`Driver` plays an operator: it reviews a change, grants exactly what it reviewed and runs it with
Optimus's own `review` and `run`, whose platform is the real `ComfyOptPlatformAdapter` connected to
the scripted service. It owns no protocol of its own. What a test reads is `Seen`: the engine's
iteration for the outcome and the receipts, and the retained leaf for the bytes.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from clo.adapters.base import PlatformAdapter
from clo.core.directed import DirectedError, discover, review, run
from clo.core.directed_recovery import recover
from clo.models.directed import Budget, DirectedReview, Grant, Iteration, Resources
from clo.models.manifest import Manifest

from comfy_opt.adapter import ComfyOptPlatformAdapter, Connect
from comfy_opt.change import Candidate, SetControl, inspect_version, prepare_change
from comfy_opt.comfy_client import (
    ComfyUnreachableError,
    ExecutionError,
    OutputRef,
    RunOutcome,
)
from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.retained import RetainedError, read
from tests.support.catalogs import link, node_spec, widget
from tests.support.checks import (
    add_image_loader,
    add_node,
    declare_slots,
    place_image,
    write_bindings,
    write_workflow_inputs,
)
from tests.support.directed import recorded_target, use_available_checkpoint
from tests.support.fakes import Connector
from tests.support.png import png_bytes
from tests.support.proposals import commit_parent, edit_template
from tests.support.recorded import CHECKPOINT_CHOICES, recorded_catalog
from tests.support.standalone import set_platform_config
from tests.support.targets import git

REFERENCE_BYTES = b"\x89PNG not a real image"
APPROVED_SEED = 42
SCOPE = ("20",)
TINT = SetControl(node_id="20", key="strength", value=0.15)
TINT_REQUEST: dict[str, object] = {"edits": [{"node_id": "20", "key": "strength", "value": 0.15}]}

type Enqueue = Literal["accept", "die_before_accept", "lose_acknowledgement", "reject"]


class Interrupted(BaseException):
    """The process running the code under test died here. Nothing catches it on purpose."""


@dataclass
class Job:
    prompt_id: str
    graph: dict[str, Any]
    error: ExecutionError | None


class ScriptedComfy:
    """A ComfyUI server that answers from memory and keeps its own count of accepted work.

    `accepted` is the external record of enqueues the server took. `enqueue_calls` also counts
    the ones that never arrived. `enqueue` scripts the n-th enqueue (0-based), `accept` after the
    end. `runtime_error_at` makes the n-th accepted job end in a node error with no image. A job
    renders bytes that depend on its graph, so an unchanged graph renders identical bytes.
    """

    def __init__(
        self,
        *,
        enqueue: Sequence[Enqueue] = (),
        runtime_error_at: Collection[int] = (),
        die_on_first_await: bool = False,
        checkpoints: tuple[str, ...] = CHECKPOINT_CHOICES,
        withhold: Collection[str] = (),
        await_dies_at: Collection[int] = (),
        lose_fetch_at: Collection[int] = (),
        listings: Sequence[int] = (),
        distinct_fetches: bool = False,
    ) -> None:
        self.withhold = set(withhold)
        """Saver nodes whose image the server says it has but never produced."""
        self.await_dies_at = set(await_dies_at)
        """The n-th accepted jobs (0-based) whose first wait ends in the process dying."""
        self.lose_fetch_at = set(lose_fetch_at)
        """The n-th fetches (1-based, over the service's life) the connection drops during."""
        self.listings = tuple(listings)
        """How many images each saver lists on the n-th output query, the last one repeating."""
        self.distinct_fetches = distinct_fetches
        """Every fetch that arrives returns another valid image, so a replaced file shows."""
        self.fetches = 0
        self.on_fetch: Callable[[], None] | None = None
        """Runs once as the next fetch begins, so an overlap needs no threads or timing."""
        self.queries: list[tuple[str, str]] = []
        """Each wait or output query the server answered, as (kind, job)."""
        self.enqueue = list(enqueue)
        self.runtime_error_at = set(runtime_error_at)
        self.die_on_first_await = die_on_first_await
        self.checkpoints = checkpoints
        self.accepted: list[Job] = []
        self.enqueue_calls = 0
        self.uploads: list[str] = []
        self.uploaded: list[bytes] = []
        """The bytes each upload held when the server took it."""
        self._jobs: dict[str, Job] = {}

    # What a test reads back from the server

    @property
    def submissions(self) -> int:
        return len(self.accepted)

    def rendered(self, prompt_id: str) -> bytes:
        return _render(self._jobs[prompt_id].graph)

    def forget_jobs(self) -> None:
        """The server restarted and its history is gone."""
        self._jobs.clear()

    def forget_job(self, prompt_id: str) -> None:
        """The server no longer holds this one job."""
        del self._jobs[prompt_id]

    # The catalog a review reads

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        catalog = recorded_catalog()
        nodes = {**catalog.nodes, "LoadImage": node_spec("LoadImage", widget("image"))}
        nodes["ImageTint"] = NodeSpec(
            class_type="ImageTint",
            inputs=(
                link("images").model_copy(update={"type": "IMAGE"}),
                InputSpec(
                    name="strength", kind="widget", type="FLOAT", minimum=0.0, maximum=1.0
                ),
                widget("colour"),
            ),
            outputs=("IMAGE",),
        )
        checkpoint = nodes["CheckpointLoaderSimple"]
        nodes["CheckpointLoaderSimple"] = checkpoint.model_copy(
            update={
                "inputs": tuple(
                    i.model_copy(update={"choices": self.checkpoints})
                    if i.name == "ckpt_name"
                    else i
                    for i in checkpoint.inputs
                )
            }
        )
        return NodeCatalog(nodes={t: s for t, s in nodes.items() if t in class_types})

    # The run source

    def check_reachable(self) -> None:
        return None

    def upload_reference(self, source: Path, name: str) -> str:
        self.uploads.append(name)
        self.uploaded.append(source.read_bytes())
        return f"stored-{name}"

    def submit(self, graph: Mapping[str, Any]) -> str:
        scripted = self.enqueue_calls < len(self.enqueue)
        script = self.enqueue[self.enqueue_calls] if scripted else None
        self.enqueue_calls += 1
        if script == "die_before_accept":
            raise Interrupted
        if script == "reject":
            raise ComfyOptError("comfy_rejected", "the server refused the graph", {})
        index = len(self.accepted)
        error = (
            ExecutionError("3", "KSampler", "out of memory", "OutOfMemoryError")
            if index in self.runtime_error_at
            else None
        )
        job = Job(f"server-{index + 1:04d}", _copy(graph), error)
        self.accepted.append(job)
        self._jobs[job.prompt_id] = job
        if script == "lose_acknowledgement":
            raise ComfyUnreachableError("the connection dropped before the acknowledgement")
        return job.prompt_id

    def await_completion(self, prompt_id: str, *, timeout_s: float = 600.0) -> RunOutcome:
        self.queries.append(("wait", prompt_id))
        if self.die_on_first_await:
            self.die_on_first_await = False
            raise Interrupted
        job = self._known(prompt_id)
        if self.accepted.index(job) in self.await_dies_at:
            self.await_dies_at.discard(self.accepted.index(job))
            raise Interrupted
        return RunOutcome(prompt_id, "error" if job.error else "success", job.error)

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]:
        self.queries.append(("outputs", prompt_id))
        job = self._known(prompt_id)
        if job.error:
            return ()
        savers = sorted(
            node for node, spec in job.graph.items() if spec["class_type"] == "SaveImage"
        )
        asked = sum(1 for kind, job_id in self.queries if (kind, job_id) == ("outputs", prompt_id))
        count = self.listings[min(asked, len(self.listings)) - 1] if self.listings else 1
        tails = [f"{_SPLIT}{n}" if self.listings else "" for n in range(count)]
        return tuple(
            OutputRef(node, "images", "", f"{prompt_id}{_SPLIT}{node}{tail}.png", "output")
            for node in savers
            if node not in self.withhold
            for tail in tails
        )

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        event, self.on_fetch = self.on_fetch, None
        if event is not None:
            event()
        self.fetches += 1
        if self.fetches in self.lose_fetch_at:
            raise ComfyUnreachableError("the connection dropped during the fetch")
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / ref.filename
        prompt_id = ref.filename.removesuffix(".png").split(_SPLIT)[0]
        graph = self._known(prompt_id).graph
        path.write_bytes(
            png_bytes(8, 4, (self.fetches % 256, 0, 0)) if self.distinct_fetches else _render(graph)
        )
        return path

    def logs(self, max_lines: int = 2000) -> str | None:
        return None

    def _known(self, prompt_id: str) -> Job:
        job = self._jobs.get(prompt_id)
        if job is None:
            raise ComfyOptError(
                "comfy_response_unrecognized",
                f"the server holds no job {prompt_id!r}",
                {"prompt_id": prompt_id},
            )
        return job


_SPLIT = "__"


def _by_replica(seeds: Sequence[Any]) -> tuple[dict[str, int], ...]:
    """The engine's realized seeds as one mapping per replica."""
    replicas = sorted({s.replica for s in seeds})
    return tuple({s.location: s.value for s in seeds if s.replica == r} for r in replicas)


def _copy(graph: Mapping[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(dict(graph))


def _render(graph: Mapping[str, Any]) -> bytes:
    digest = hashlib.sha256(repr(sorted(graph.items())).encode()).digest()
    return png_bytes(8, 4, (digest[0], digest[1], digest[2]))


def tint_target(
    tmp_path: Path,
    *,
    reference: bool = True,
    savers: int = 1,
    tracked: bool = True,
    seed: int | None = None,
) -> Path:
    """The recorded text-to-image graph with an available checkpoint, a tint node between the
    decoder and the saver (strength 0, so no tint yet) and, unless `reference` is false, one
    bound reference image. Without it the target is goal-free: it has no `goal.yaml`. With
    `savers` of 2 the tinted image is also saved by a second node, "12". With `tracked` false
    the bound image sits in the project but was never added to Git. A `seed` pins the sampler's
    seed in the project's workflow inputs."""
    target = recorded_target(tmp_path)
    use_available_checkpoint(target)
    add_node(target, "20", "ImageTint", {"strength": 0.0, "colour": "#ff0000"})
    if savers == 2:
        add_node(target, "12", "SaveImage", {"filename_prefix": "b"})

    def rewire(template: dict[str, Any]) -> None:
        template["20"]["inputs"]["images"] = ["8", 0]
        template["9"]["inputs"]["images"] = ["20", 0]
        if savers == 2:
            template["12"]["inputs"]["images"] = ["20", 0]

    edit_template(target, rewire)
    if reference:
        add_image_loader(target, "11")
        if seed is None:
            declare_slots(target, ("subject", "11"))
        if tracked:
            place_image(target)
        write_bindings(target, ("subject", "input/ref.png", "the subject to match"))
    else:
        (target / "goal.yaml").unlink()
    if seed is not None:
        # The workflow inputs file declares the slot and pins the seed; a goal file would repeat it.
        (target / "goal.yaml").unlink(missing_ok=True)
        slots = [("subject", "11")] if reference else []
        write_workflow_inputs(target, slots=slots, pins=[("3", "seed", seed)])
    commit_parent(target)
    if reference and not tracked:
        place_image(target)
    return target


# What a person or a scripted service can observe of a run

type State = Literal["completed", "partial", "failed", "refused", "uncertain", "interrupted"]


@dataclass(frozen=True)
class SlotSeen:
    node_id: str
    replica: int
    file: str | None
    path: Path | None
    sha256: str | None
    width: int | None
    height: int | None
    status: Literal["verified", "missing", "altered", "gap"]


@dataclass(frozen=True)
class Seen:
    """`state` is the engine's outcome (`completed` is its `succeeded`) or `refused` when the
    engine would not start. The identities are the ones the engine assigned."""

    state: State
    objections: tuple[str, ...] = ()
    operation_id: str | None = None
    iteration_id: str | None = None
    attempt_id: str | None = None
    prompt_id: str | None = None
    receipts: tuple[tuple[int, str | None, str], ...] = ()
    """Each replica's (replica, job, state) as the engine recorded the platform's receipt."""
    seeds: tuple[dict[str, int], ...] = ()
    """Each replica's realized seeds, as the retained leaf records them."""
    outputs: tuple[dict[str, Any], ...] = ()
    """Each slot the engine recorded for the attempt, with the platform's explanation of a gap."""
    failures: tuple[str | None, ...] = ()
    """Each replica's own fault message as the retained leaf records it, `None` for none."""
    graph_sha256: str | None = None
    failure: str | None = None
    slots: tuple[SlotSeen, ...] = ()
    iteration: Iteration | None = None


@dataclass(frozen=True)
class Ids:
    """The identities of one attempt, as the engine assigned them to a run."""

    operation_id: str = "op-1"
    iteration_id: str = ""
    attempt_id: str = ""

    def kwargs(self) -> dict[str, str]:
        return {
            "operation_id": self.operation_id,
            "iteration_id": self.iteration_id,
            "attempt_id": self.attempt_id,
        }


def granted(reviewed: DirectedReview) -> Grant:
    """What an operator who read this review would allow: that candidate and nothing wider."""
    work = reviewed.expected_work
    return Grant(
        candidate_digest=reviewed.candidate_digest,
        base_commit=reviewed.base.commit,
        expected_head=reviewed.project_head,
        allowed_paths=reviewed.scope.allowed_paths,
        targets=reviewed.targets,
        inputs={item.slot: item.sha256 for item in reviewed.inputs},
        resources=Resources(replicas=work.replicas, outputs=work.outputs),
        budget=Budget(submissions=work.submissions),
    )


class Driver:
    """Reviews, grants and runs one change against a scripted service with the installed engine."""

    def __init__(
        self,
        tmp_path: Path,
        service: ScriptedComfy | None = None,
        *,
        reference: bool = True,
        savers: int = 1,
        tracked: bool = True,
        seed: int | None = APPROVED_SEED,
        replicas: int | None = None,
    ) -> None:
        self.savers = savers
        self.target = tint_target(
            tmp_path, reference=reference, savers=savers, tracked=tracked, seed=seed
        )
        if replicas is not None:  # a drawn seed runs this many replicas
            set_platform_config(self.target, seed_replicas=replicas)
            commit_parent(self.target)
        self.service = service or ScriptedComfy()
        self.store = self.target / "clo" / "output"
        """The leaves the engine assigns, where every execution's evidence lives."""
        self.last = Ids()

    def load(self, _manifest: Manifest) -> PlatformAdapter:
        """The engine's loader: the real adapter, connected to the scripted service."""
        adapter = ComfyOptPlatformAdapter(cast(Connect, Connector(self.service)))
        return cast(PlatformAdapter, adapter)  # the Protocol's class attributes are invariant

    def inputs(self) -> dict[str, str]:
        """The identity of each bound image a review of the project's version would show."""
        return dict(inspect_version(self.target, self.service).inputs)

    def candidate(self, edits: Sequence[SetControl] = (TINT,)) -> Candidate:
        """The change as the offline preparation judges it: a read-only preview of the project."""
        return prepare_change(
            self.target, self.service, scope=SCOPE, inputs=self.inputs(), edits=edits
        )

    def review(self, request: dict[str, object] | None = None) -> DirectedReview:
        head = git(self.target, "rev-parse", "HEAD")
        return review(self.target, head, TINT_REQUEST if request is None else request, self.load)

    def run(
        self,
        operation: str = "op-1",
        *,
        request: dict[str, object] | None = None,
        tamper: Callable[[Driver], None] | None = None,
        reviewed: DirectedReview | None = None,
    ) -> Seen:
        """Review `request`, grant what was reviewed, optionally let `tamper` change the world,
        and run it under `operation`."""
        reviewed = reviewed or self.review(request)
        grant = granted(reviewed)
        if tamper is not None:
            tamper(self)
        try:
            done = run(
                self.target,
                reviewed.model_dump(mode="json"),
                grant.model_dump(mode="json"),
                operation,
                self.load,
            )
        except DirectedError as error:
            return Seen(state="refused", objections=(f"{error.code}: {error}",))
        except Interrupted:
            self._note(operation)
            return Seen(state="interrupted", operation_id=operation)
        return self._seen(done)

    def _note(self, operation: str) -> None:
        """Remember the identities of an attempt the process died in, from the engine's record."""
        (found,) = (i for i in discover(self.target) if i.operation_id == operation)
        self.last = Ids(operation, found.iteration_id, f"{found.iteration_id}-attempt-001")

    def _seen(self, done: Iteration) -> Seen:
        attempt = done.attempts[-1]
        self.last = Ids(done.operation_id, done.iteration_id, attempt.attempt_id)
        accepted = [s.reference for s in attempt.submissions if s.state == "accepted"]
        states: dict[str, State] = {
            "succeeded": "completed",
            "partial": "partial",
            "failed": "failed",
            "uncertain": "uncertain",
            "not_submitted": "refused",
        }
        state = states[attempt.outcome]
        return Seen(
            state=state,
            objections=() if attempt.detail is None else (attempt.detail,),
            operation_id=done.operation_id,
            iteration_id=done.iteration_id,
            attempt_id=attempt.attempt_id,
            prompt_id=accepted[0] if accepted else None,
            receipts=tuple((s.replica, s.reference, s.state) for s in attempt.submissions),
            seeds=_by_replica(attempt.seeds),
            outputs=tuple(o.model_dump(mode="json") for o in attempt.outputs),
            iteration=done,
        )

    def recover(self, ids: Ids | None = None) -> Seen:
        """Ask the installed engine to resolve an attempt from the platform's own record of its
        job: no candidate checkout, and the platform may look up but never submit."""
        ids = ids or self.last
        try:
            done = recover(self.target, ids.iteration_id, self.load)
        except DirectedError as error:
            return Seen(state="refused", objections=(f"{error.code}: {error}",))
        return self._seen(done)

    def reopen(self, ids: Ids | None = None) -> Seen:
        """An attempt's evidence read from its leaf alone: no checkout, service or evaluator."""
        ids = ids or self.last
        try:
            found = read(self.target, **ids.kwargs())
        except RetainedError as error:
            return Seen(state="refused", objections=(str(error),))
        evidence = found.evidence
        accepted = [r.prompt_id for r in found.receipts if r.state == "accepted"]
        states: dict[str, State] = {
            "succeeded": "completed", "partial": "partial", "failed": "failed",
            "uncertain": "uncertain",
        }  # fmt: skip
        return Seen(
            state=states[found.state],
            operation_id=ids.operation_id,
            iteration_id=ids.iteration_id,
            attempt_id=ids.attempt_id,
            prompt_id=accepted[0] if accepted else None,
            receipts=tuple((r.replica, r.prompt_id, r.state) for r in found.receipts),
            seeds=tuple(r.seeds for r in sorted(evidence.replicas, key=lambda r: r.index)),
            failures=tuple(
                None if r.failure is None else r.failure.message
                for r in sorted(evidence.replicas, key=lambda r: r.index)
            ),
            graph_sha256=evidence.graph_sha256,
            failure=found.failure,
            slots=tuple(
                SlotSeen(
                    node_id=s.node_id,
                    replica=s.replica,
                    file=s.file,
                    path=s.path,
                    sha256=s.sha256,
                    width=s.width,
                    height=s.height,
                    status=s.status,
                )
                for s in found.slots
            ),
        )

    def assert_no_checkout(self) -> None:
        """The engine's detached checkouts are gone: only the project is registered."""
        assert git(self.target, "worktree", "list", "--porcelain").count("worktree ") == 1
