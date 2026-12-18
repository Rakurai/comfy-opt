"""A scripted ComfyUI service and a driver for rendering one reviewed change offline.

`ScriptedComfy` stands in for the server. It counts what it actually accepted, independently of
anything the code under test records, and can fail an enqueue or its acknowledgement the way a dead
process or a lost connection does. It is both the node-catalog source of a review and the
`RunSource` of a run, so one object plays the server for both.

`Driver` is the only place that names the execution entry points. Their module, function names and
keyword arguments are provisional (the slice design records them as such): the tests assert what a
person or a scripted service can observe, through `Seen`, and `_seen` below maps whatever the
implementation returns onto it. Changing a provisional name means editing this file alone.
"""

from __future__ import annotations

import copy
import hashlib
import importlib
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, Literal

from comfy_opt.change import Candidate, SetControl, prepare_change
from comfy_opt.comfy_client import (
    ComfyUnreachableError,
    ExecutionError,
    OutputRef,
    RunOutcome,
)
from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec
from comfy_opt.core.errors import ComfyOptError
from tests.support.catalogs import link, node_spec, widget
from tests.support.checks import (
    add_image_loader,
    add_node,
    declare_slots,
    place_image,
    write_bindings,
)
from tests.support.directed import recorded_target, use_available_checkpoint
from tests.support.png import png_bytes
from tests.support.proposals import commit_parent, edit_template
from tests.support.recorded import CHECKPOINT_CHOICES, recorded_catalog

PRODUCT_MODULE = "comfy_opt.directed_run"
"""Provisional home of the execution entry points."""

REFERENCE_BYTES = b"\x89PNG not a real image"
APPROVED_SEED = 42
TINT = SetControl(node_id="20", key="strength", value=0.15)
SCOPE = ("20",)

type Enqueue = Literal["accept", "die_before_accept", "lose_acknowledgement", "reject"]
type State = Literal["completed", "failed", "refused", "uncertain", "interrupted"]
type SlotStatus = Literal["verified", "missing", "altered", "gap"]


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
    ) -> None:
        self.withhold = set(withhold)
        """Saver nodes whose image the server says it has but never produced."""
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
        if self.die_on_first_await:
            self.die_on_first_await = False
            raise Interrupted
        job = self._known(prompt_id)
        return RunOutcome(prompt_id, "error" if job.error else "success", job.error)

    def run_outputs(self, prompt_id: str) -> tuple[OutputRef, ...]:
        job = self._known(prompt_id)
        if job.error:
            return ()
        savers = sorted(
            node for node, spec in job.graph.items() if spec["class_type"] == "SaveImage"
        )
        return tuple(
            OutputRef(node, "images", "", f"{prompt_id}{_SPLIT}{node}.png", "output")
            for node in savers
            if node not in self.withhold
        )

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / ref.filename
        prompt_id = ref.filename.removesuffix(".png").split(_SPLIT)[0]
        path.write_bytes(_render(self._known(prompt_id).graph))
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


def _copy(graph: Mapping[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(dict(graph))


def _render(graph: Mapping[str, Any]) -> bytes:
    digest = hashlib.sha256(repr(sorted(graph.items())).encode()).digest()
    return png_bytes(8, 4, (digest[0], digest[1], digest[2]))


def tint_target(
    tmp_path: Path, *, reference: bool = True, savers: int = 1, tracked: bool = True
) -> Path:
    """The recorded text-to-image graph with an available checkpoint, a tint node between the
    decoder and the saver (strength 0, so no tint yet) and, unless `reference` is false, one
    bound reference image. Without it the target is goal-free: it has no `goal.yaml`. With
    `savers` of 2 the tinted image is also saved by a second node, "12". With `tracked` false
    the bound image sits in the project but was never added to Git."""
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
        declare_slots(target, ("subject", "11"))
        if tracked:
            place_image(target)
        write_bindings(target, ("subject", "input/ref.png", "the subject to match"))
    else:
        (target / "goal.yaml").unlink()
    commit_parent(target)
    if reference and not tracked:
        place_image(target)
    return target


# What a person or a scripted service can observe of a run


@dataclass(frozen=True)
class SlotSeen:
    node_id: str
    replica: int
    file: str | None
    path: Path | None
    sha256: str | None
    width: int | None
    height: int | None
    status: SlotStatus


@dataclass(frozen=True)
class Seen:
    state: State
    objections: tuple[str, ...] = ()
    operation_id: str | None = None
    iteration_id: str | None = None
    attempt_id: str | None = None
    prompt_id: str | None = None
    graph_sha256: str | None = None
    base: str | None = None
    """The version the change was made against."""
    candidate: str | None = None
    controls: Mapping[str, Any] = field(default_factory=dict)
    """`"<node>.<key>"` to the value the run used."""
    inputs: Mapping[str, str] = field(default_factory=dict)
    """Bound slot to the sha256 of the image it fed."""
    seeds: Sequence[Mapping[str, int]] = ()
    """One mapping of `"<node>.<key>"` to seed per replica."""
    failure: str | None = None
    slots: tuple[SlotSeen, ...] = ()
    approval: Any = None


@dataclass(frozen=True)
class Ids:
    operation_id: str = "op-1"
    iteration_id: str = "iter-1"
    attempt_id: str = "attempt-1"

    def kwargs(self) -> dict[str, str]:
        return {
            "operation_id": self.operation_id,
            "iteration_id": self.iteration_id,
            "attempt_id": self.attempt_id,
        }


def product() -> ModuleType:
    try:
        return importlib.import_module(PRODUCT_MODULE)
    except ModuleNotFoundError as error:
        raise AssertionError(
            f"the execution interface {PRODUCT_MODULE} is not provided yet"
        ) from error


def _seen(raw: Any, approval: Any = None) -> Seen:
    """Map the implementation's result onto `Seen`. Provisional attribute names."""
    return Seen(
        state=raw.state,
        objections=tuple(getattr(raw, "objections", ())),
        operation_id=getattr(raw, "operation_id", None),
        iteration_id=getattr(raw, "iteration_id", None),
        attempt_id=getattr(raw, "attempt_id", None),
        prompt_id=getattr(raw, "prompt_id", None),
        graph_sha256=getattr(raw, "graph_sha256", None),
        base=getattr(raw, "base", None),
        candidate=getattr(raw, "candidate", None),
        controls=dict(getattr(raw, "controls", {})),
        inputs=dict(getattr(raw, "inputs", {})),
        seeds=tuple(dict(s) for s in getattr(raw, "seeds", ())),
        failure=getattr(raw, "failure", None),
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
            for s in getattr(raw, "slots", ())
        ),
        approval=approval,
    )


def _refused(error: ComfyOptError | Exception) -> Seen:
    objections = getattr(error, "objections", None) or (str(error),)
    return Seen(state="refused", objections=tuple(objections))


class Driver:
    """Reviews, approves and dispatches one change against a scripted service, and reopens it."""

    def __init__(
        self,
        tmp_path: Path,
        service: ScriptedComfy | None = None,
        *,
        reference: bool = True,
        savers: int = 1,
        tracked: bool = True,
    ) -> None:
        self.savers = savers
        self.target = tint_target(tmp_path, reference=reference, savers=savers, tracked=tracked)
        self.store = tmp_path / "store"
        self.service = service or ScriptedComfy()

    def request(self) -> dict[str, Any]:
        """What the person approves: scope, input identities, seeds, count and cost."""
        from comfy_opt.change import inspect_version

        return {
            "scope": SCOPE,
            "inputs": dict(inspect_version(self.target, self.service).inputs),
            "seeds": ({"3.seed": APPROVED_SEED},),
            "replicas": 1,
            "outputs": self.savers,
            "budget": 1,
        }

    def candidate(self, edits: Sequence[SetControl] = (TINT,)) -> Candidate:
        request = self.request()
        return prepare_change(
            self.target,
            self.service,
            scope=request["scope"],
            inputs=request["inputs"],
            edits=edits,
        )

    def run(
        self,
        ids: Ids = Ids(),
        *,
        edits: Sequence[SetControl] = (TINT,),
        approval: Any = "new",
        tamper: Callable[[Driver], None] | None = None,
        dispatch_with: Mapping[str, Any] | None = None,
    ) -> Seen:
        """Review `edits`, approve what was reviewed (`approval="new"`), optionally let `tamper`
        change the world, then dispatch with the request `dispatch_with` changes. Pass an earlier
        approval to reuse it and `None` for no approval."""
        module = product()
        request = self.request()
        if approval == "new":
            try:
                approval = module.approve(self.candidate(edits), **ids.kwargs(), **request)
            except (ComfyOptError, module.Refusal) as error:
                return _refused(error)
        if tamper is not None:
            tamper(self)
        current = {**request, **(dispatch_with or {})}
        try:
            raw = module.dispatch(
                self.target,
                self.service,
                approval,
                store=self.store,
                edits=tuple(current.pop("edits", edits)),
                platform_policy=None,
                **ids.kwargs(),
                **current,
            )
        except (ComfyOptError, module.Refusal) as error:
            return _refused(error)
        except Interrupted:
            return Seen(state="interrupted", approval=approval)
        return _seen(raw, approval)

    def reopen(self, ids: Ids = Ids(), *, with_service: bool = True) -> Seen:
        """Reopen an earlier attempt from the store alone. With the service it may query a known
        job; it never enqueues."""
        module = product()
        try:
            raw = module.reopen(
                self.store,
                **ids.kwargs(),
                source=self.service if with_service else None,
            )
        except (ComfyOptError, module.Refusal) as error:
            return _refused(error)
        return _seen(raw)
