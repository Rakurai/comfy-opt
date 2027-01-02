"""Native ComfyUI execution of one Loam run (adapter call ``execute``).

One queued prompt is one draw. ComfyUI handles submission, tracking and
targeted cancellation. Originals stay on the shared project filesystem.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import re
import secrets
import uuid
from collections.abc import Coroutine, Iterator
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from jsonpointer import JsonPointer
from loam.adapter import Assignment, Context, ExecuteReport, ExecutionResult, MediaFacts, MediaIssue
from loam.models import Diagnostic
from PIL import Image

from .movies import DecodeBudget, validate_movie
from .progress import DrawProgress, watch
from .shared import (
    LOADER_WIDGETS,
    SAVER_KINDS,
    BindingProblem,
    SharedMedia,
    binding_map,
    frozen_loader_conflict,
    media_category,
    verify_bindings,
)
from .sources import MAX_SEED
from .validate import _controls_shape, _is_graph, _is_link, object_info, seed_checks, writer_problem

type Object = dict[str, Any]

RENDER_DEFAULT_URL = "http://127.0.0.1:8188"
RENDER_POLL_SECONDS = 1.0
RENDER_CANCEL_GRACE_SECONDS = 5.0
RENDER_VANISHED_POLLS = 5
RENDER_MAX_SEED = 2**53
RENDER_RESOURCE_INPUTS = (
    "ckpt_name",
    "lora_name",
    "vae_name",
    "unet_name",
    "clip_name",
    "control_net_name",
    "model_name",
    "upscale_model",
    "image",
    "mask",
    "embedding",
)


class RenderBlocked(Exception):
    """A request failed in a way that carries classified diagnostics."""

    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        super().__init__(diagnostics[0].message if diagnostics else "blocked")
        self.diagnostics = diagnostics


@dataclass
class RenderControl:
    path: str
    policy: str
    start: int


@dataclass
class RenderRun:
    ctx: Context
    assignment: Assignment
    report: ExecuteReport
    client: httpx.AsyncClient
    graph: Object
    controls: list[RenderControl]
    media: SharedMedia
    seen: set[Path]
    names: dict[str, str]
    client_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    rejected: list[Diagnostic] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cancel_by: float | None = None

    def cancellation_deadline(self) -> float:
        """A pending submission, targeted cancellation and verification share one budget."""
        if self.cancel_by is None:
            self.cancel_by = asyncio.get_running_loop().time() + RENDER_CANCEL_GRACE_SECONDS
        return self.cancel_by


@dataclass
class RenderDraw:
    outcome: str  # completed | failed | cached | halted
    blocking: bool = False
    stop_remaining: bool = False
    halt: Diagnostic | None = None


def _diag(category: Any, message: str, subject: str | None = None, **details: Any) -> Diagnostic:
    return Diagnostic(category=category, message=message, subject=subject, details=details)


def _json(value: Object) -> str:
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def _expired(deadline: datetime | None) -> bool:
    return deadline is not None and datetime.now(deadline.tzinfo) >= deadline


def _overrides(run: RenderRun, graph: Object, draw: int) -> list[Object]:
    applied: list[Object] = []
    for control in run.controls:
        value = (
            control.start
            if control.policy == "fixed"
            else control.start + draw - 1
            if control.policy == "increment"
            else secrets.randbelow(RENDER_MAX_SEED)
        )
        JsonPointer(control.path).set(graph, value, inplace=True)
        applied.append({"path": control.path, "policy": control.policy, "value": value})
    return applied


# --- HTTP -------------------------------------------------------------------


async def _request(
    client: httpx.AsyncClient, method: str, url: str, **kwargs: Any
) -> httpx.Response:
    try:
        response = await client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise RenderBlocked(
            [
                _diag(
                    "infrastructure",
                    f"ComfyUI is unreachable: {type(exc).__name__}",
                    url=str(client.base_url),
                )
            ]
        ) from exc
    if response.status_code >= 500:
        raise RenderBlocked(
            [
                _diag(
                    "infrastructure",
                    f"ComfyUI answered {response.status_code} for {method} {url}",
                    status=response.status_code,
                )
            ]
        )
    return response


def _json_body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _classify_validation(error: Object, node: str | None, class_type: str | None) -> Diagnostic:
    kind = str(error.get("type", ""))
    extra = error.get("extra_info") or {}
    input_name = extra.get("input_name") if isinstance(extra, dict) else None
    message = str(error.get("message", "")) or kind
    detail = str(error.get("details", ""))
    if kind == "missing_node_type" or (
        kind == "value_not_in_list"
        and isinstance(input_name, str)
        and input_name in RENDER_RESOURCE_INPUTS
    ):
        category = "dependency"
    elif kind == "exception_during_validation":
        category = "other"
    else:
        category = "candidate"
    details: Object = {"type": kind}
    if node is not None:
        details["node"] = node
    if class_type:
        details["class_type"] = class_type
    if input_name:
        details["input"] = input_name
    if detail:
        details["detail"] = detail
    if isinstance(extra, dict) and "received_value" in extra:
        details["received_value"] = extra["received_value"]
    return _diag(category, message, node, **details)


def _validation_diagnostics(response: httpx.Response) -> list[Diagnostic]:
    body = _json_body(response)
    diagnostics: list[Diagnostic] = []
    if isinstance(body, dict):
        for node, info in (body.get("node_errors") or {}).items():
            for error in info.get("errors", []):
                diagnostics.append(_classify_validation(error, str(node), info.get("class_type")))
        error = body.get("error")
        if not diagnostics and isinstance(error, dict):
            diagnostics.append(_classify_validation(error, None, None))
        elif not diagnostics and isinstance(error, str):
            diagnostics.append(_diag("candidate", error))
    if not diagnostics:
        diagnostics.append(
            _diag(
                "other",
                f"ComfyUI rejected the prompt with status {response.status_code}",
                status=response.status_code,
            )
        )
    return diagnostics


def _classify_runtime(error: Object) -> Diagnostic:
    kind = str(error.get("exception_type", ""))
    message = str(error.get("exception_message", "")).strip() or kind or "execution failed"
    node = error.get("node_id")
    text = f"{kind} {message}".lower()
    if "interrupt" in text:
        category = "stop"
    elif any(t in text for t in ("out of memory", "outofmemory", "cuda error")):
        category = "infrastructure"
    elif any(t in text for t in ("no such file", "file not found", "does not exist", "missing")):
        category = "dependency"
    elif any(t in text for t in ("size mismatch", "mat1 and mat2", "shape", "must match")):
        category = "candidate"
    else:
        category = "other"
    details: Object = {"exception_type": kind}
    if node is not None:
        details["node"] = str(node)
    if error.get("node_type"):
        details["class_type"] = error["node_type"]
    return _diag(category, message, None if node is None else str(node), **details)


# --- queue and history ------------------------------------------------------


async def _history(run: RenderRun, pid: str) -> Object | None:
    response = await _request(run.client, "GET", f"/history/{pid}")
    body = _json_body(response)
    if response.status_code == 200 and isinstance(body, dict):
        entry = body.get(pid)
        return entry if isinstance(entry, dict) else None
    return None


def _finished(entry: Object) -> bool:
    status = entry.get("status")
    if not isinstance(status, dict):
        return True
    return bool(status.get("completed")) or status.get("status_str") in ("success", "error")


async def _queue_state(run: RenderRun, pid: str) -> str | None:
    response = await _request(run.client, "GET", "/queue")
    body = _json_body(response)
    if not isinstance(body, dict):
        return None
    for key, state in (("queue_running", "running"), ("queue_pending", "pending")):
        for item in body.get(key) or []:
            ident = item[1] if isinstance(item, list) and len(item) > 1 else None
            if ident == pid:
                return state
    return None


async def _until_stop[T](
    ctx: Context, operation: Coroutine[Any, Any, T], *, grace: RenderRun | None = None
) -> T | None:
    """Interrupt pending I/O on Stop or deadline, optionally sharing the run’s grace period."""
    deadline = ctx.deadline
    remaining = (deadline - datetime.now(deadline.tzinfo)).total_seconds() if deadline else None
    work = asyncio.create_task(operation)
    stop = asyncio.create_task(ctx.stop.wait())
    try:
        await asyncio.wait((work, stop), timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
        if not work.done() and grace:
            budget = grace.cancellation_deadline() - asyncio.get_running_loop().time()
            await asyncio.wait((work,), timeout=budget)
        return work.result() if work.done() else None
    finally:
        work.cancel()
        stop.cancel()
        await asyncio.gather(work, stop, return_exceptions=True)


async def _poll(run: RenderRun, pid: str, delay: bool) -> tuple[Object | None, str | None]:
    if delay:
        await asyncio.sleep(RENDER_POLL_SECONDS)
    entry = await _history(run, pid)
    if entry is not None and _finished(entry):
        return entry, None
    return entry, await _queue_state(run, pid)


async def _wait(run: RenderRun, pid: str, progress: DrawProgress) -> Object | None:
    missing = 0
    flag: bool | None = None
    while True:
        # queued() suspends or renews ctx.deadline. Scope the timer to one poll.
        if _halt_reason(run):
            return None
        poll = await _until_stop(run.ctx, _poll(run, pid, flag is not None))
        if poll is None:
            return None
        entry, state = poll
        if entry is not None and _finished(entry):
            return entry
        if state is None and entry is None:
            missing += 1
            if missing >= RENDER_VANISHED_POLLS:
                raise RenderBlocked(
                    [
                        _diag(
                            "infrastructure",
                            "ComfyUI no longer knows the submitted job; it may have restarted.",
                            prompt_id=pid,
                        )
                    ]
                )
        else:
            missing = 0
        waiting = state == "pending"
        if waiting != flag:
            flag = waiting
            run.ctx.queued(waiting)
        await progress.queue(state)


async def _cancel(run: RenderRun, pid: str) -> bool:
    """Ask ComfyUI to cancel exactly this job; never interrupt or clear anything else."""
    try:
        response = await _request(run.client, "POST", f"/api/jobs/{pid}/cancel")
        if response.status_code < 300:
            return True
        if await _queue_state(run, pid) == "pending":
            fallback = await _request(run.client, "POST", "/queue", json={"delete": [pid]})
            return fallback.status_code < 300
    except RenderBlocked:
        return False
    return False


async def _settle(run: RenderRun, pid: str) -> tuple[Object | None, bool]:
    """After cancellation: return a finished history entry and whether the job is still live."""
    while True:
        try:
            entry = await _history(run, pid)
            if entry is not None and _finished(entry):
                return entry, False
            if await _queue_state(run, pid) is None:
                return None, False
        except RenderBlocked:
            return None, True
        await asyncio.sleep(0.5)


# --- outputs ----------------------------------------------------------------


def _iter_outputs(entry: Object) -> Iterator[tuple[str, Object]]:
    outputs = entry.get("outputs")
    if not isinstance(outputs, dict):
        return
    for node, groups in outputs.items():
        if not isinstance(groups, dict):
            continue
        for items in groups.values():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and "filename" in item:
                        yield str(node), item


def _messages(entry: Object) -> list[tuple[str, Object]]:
    status = entry.get("status")
    raw = status.get("messages") if isinstance(status, dict) else None
    found: list[tuple[str, Object]] = []
    for message in raw or []:
        if isinstance(message, list) and len(message) == 2 and isinstance(message[1], dict):
            found.append((str(message[0]), message[1]))
    return found


def _cached_nodes(entry: Object) -> set[str]:
    cached: set[str] = set()
    for name, data in _messages(entry):
        if name == "execution_cached":
            cached.update(str(n) for n in data.get("nodes", []))
    return cached


def _prefix(scope: str, node: str) -> str:
    token = (
        node if re.fullmatch(r"[0-9]+", node) else "n" + hashlib.sha256(node.encode()).hexdigest()
    )
    return f"Loam/managed/{scope}/{token}"


def _result_path(run: RenderRun, node: str, item: Object) -> Path:
    kind = SAVER_KINDS.get(run.graph.get(node, {}).get("class_type", ""))
    if not kind:
        raise ValueError("Unexpected producer")
    suffix = "mp4" if kind == "video" else "png"
    prefix = Path(_prefix(run.assignment.output_scope, node))
    name = item["filename"]
    if (
        item.get("type") != "output"
        or item.get("subfolder") != prefix.parent.as_posix()
        or not isinstance(name, str)
        or not re.fullmatch(rf"{prefix.name}_[0-9]{{5,}}_\.{suffix}", name)
    ):
        raise ValueError("Wrong file type, scope or saver name")
    path = run.media.resolve(f"{prefix.parent}/{name} [output]")
    return path


def _verified_image(path: Path) -> MediaFacts:
    with Image.open(path) as image:
        image.load()
        return MediaFacts(
            "image",
            image.get_format_mimetype() or "application/octet-stream",
            image.width,
            image.height,
        )


@dataclass
class Collection:
    files: dict[Path, str] = field(default_factory=dict)
    producers: dict[str, str] = field(default_factory=dict)
    rejected: list[Diagnostic] = field(default_factory=list)
    cached: bool = False
    media: Object = field(default_factory=dict)

    def record(self, run: RenderRun, node: str, path: Path, facts: MediaFacts) -> None:
        relative = path.relative_to(run.media.root).as_posix()
        self.media[relative] = asdict(facts)
        run.seen.add(path)
        self.files[path] = facts.media_type
        self.producers[relative] = node


async def _collect(run: RenderRun, draw: int, entry: Object, result: Collection) -> None:
    cached = _cached_nodes(entry)
    groups: dict[str, list[Object]] = {}
    for node, item in _iter_outputs(entry):
        if item.get("type") not in ("input", "temp"):
            groups.setdefault(node, []).append(item)

    budget = DecodeBudget()
    for node, items in groups.items():
        kind = run.graph.get(node, {}).get("class_type")
        if node in cached and kind in SAVER_KINDS:
            run.notes.append(f"Draw {draw} omitted cached output from node {node}.")
            result.cached = True
            continue
        movie = kind == "SaveVideo"
        candidates: dict[str, Path] = {}
        for item in items:
            name = str(item["filename"])
            if movie and (name.endswith(".png") or name in candidates):
                continue
            try:
                path = await asyncio.to_thread(_result_path, run, node, item)
                if path in run.seen:
                    raise ValueError("Previously reported output")
                if movie:
                    candidates[name] = path
                else:
                    result.record(run, node, path, await asyncio.to_thread(_verified_image, path))
            except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
                problem = str(exc) if isinstance(exc, ValueError) else "cannot read media"
                result.rejected.append(
                    _diag("other", f"Output {name} rejected: {problem}", node, file=name)
                )

        for name, path in candidates.items():
            issue: MediaIssue
            if len(candidates) != 1:
                issue = "unsupported"
                problem = "Ambiguous movie delivery"
            else:
                facts = await validate_movie(path, run.ctx.stop, budget)
                if not facts.issue and facts.kind == "video":
                    result.record(run, node, path, facts)
                    continue
                issue = facts.issue or "unsupported"
                problem = facts.reason or "Expected a movie"
            diagnostic = _diag(
                media_category(issue, invalid="other"),
                f"Output {name} rejected: {problem}",
                node,
                file=name,
                issue=issue,
            )
            result.rejected.append(diagnostic)


async def _late(run: RenderRun, draw: int, files: Collection) -> None:
    for path in files.files:
        await run.report.late(draw, path)
    if files.files:
        run.notes.append(f"Draw {draw} left {len(files.files)} late file(s) unrecorded.")


# --- one draw ---------------------------------------------------------------


def _save_image_inputs(graph: Object, bindings: dict[str, str]) -> dict[str, list[str]]:
    """Trace submitted links only. A path does not establish visual influence."""
    result: dict[str, list[str]] = {}
    for node, definition in graph.items():
        if definition["class_type"] not in SAVER_KINDS:
            continue
        seen: set[str] = set()
        pending = [node]
        while pending:
            current = pending.pop()
            if current in seen or current not in graph:
                continue
            seen.add(current)
            pending.extend(
                str(value[0]) for value in graph[current]["inputs"].values() if _is_link(value)
            )
        result[node] = sorted({bindings[key] for key in seen if key in bindings})
    return result


async def _launch(run: RenderRun, draw: int, progress: DrawProgress) -> str | RenderDraw:
    """Submit one draw. Returns its prompt id, or a failed draw already reported."""
    graph = copy.deepcopy(run.graph)
    overrides = _overrides(run, graph, draw)
    # Stable operational routing preserves ComfyUI's cache for identical prompts.
    for key, node in graph.items():
        if node["class_type"] in SAVER_KINDS:
            node["inputs"]["filename_prefix"] = _prefix(run.assignment.output_scope, key)
    evidence: Object = {"draw": draw, "overrides": overrides}
    try:
        values = run.names
        for node, name in values.items():
            graph[node]["inputs"][LOADER_WIDGETS[graph[node]["class_type"]]] = name
        evidence["uploads"] = values
        if "savers" in run.assignment.controls:
            evidence["savers"] = [
                row | {"prefix": _prefix(run.assignment.output_scope, row["node"])}
                for row in run.assignment.controls["savers"]
            ]
        if values:
            evidence["save_image_inputs"] = _save_image_inputs(
                graph, binding_map(run.assignment.controls)
            )
        evidence["seeds"] = {item["path"]: item["value"] for item in overrides}
        evidence["output_scope"] = run.assignment.output_scope
        run.assignment.submitted_dir.mkdir(parents=True, exist_ok=True)
        name = f"draw-{draw:04d}.json"
        await asyncio.to_thread((run.assignment.submitted_dir / name).write_text, _json(graph))
        evidence["file"] = name
        await progress.send("submitting")
        if reason := _halt_reason(run):
            return RenderDraw("halted", halt=reason)
        submission = _request(
            run.client, "POST", "/prompt", json={"prompt": graph, "client_id": run.client_id}
        )
        try:
            response = await _until_stop(run.ctx, submission, grace=run)
        except RenderBlocked:
            if _halt_reason(run) is None:
                raise
            response = None
        if response is None:
            evidence["status"] = "unconfirmed"
            await run.report.submitted(draw, evidence)
            diagnostic = _diag(
                "stop" if run.ctx.stop.is_set() else "limit",
                "Submission unconfirmed. No prompt ID received. ComfyUI may still finish.",
            )
            return RenderDraw("halted", halt=diagnostic)
        body = _json_body(response)
        if response.status_code == 200 and isinstance(body, dict) and body.get("prompt_id"):
            if body.get("node_errors"):
                run.rejected = _validation_diagnostics(response)
            else:
                run.rejected = []
            pid = str(body["prompt_id"])
            evidence["prompt_id"] = pid
            await run.report.submitted(draw, evidence)
            return pid
        raise RenderBlocked(_validation_diagnostics(response))
    except RenderBlocked as blocked:
        await run.report.submitted(draw, evidence)
        await run.report.finished(draw, "failed", {"submitted": False}, blocked.diagnostics)
        return RenderDraw("failed", _blocks(blocked.diagnostics))


def _blocks(diagnostics: list[Diagnostic]) -> bool:
    return any(d.category in ("candidate", "dependency", "infrastructure") for d in diagnostics)


def _runtime_diagnostics(entry: Object) -> list[Diagnostic]:
    diagnostics = [
        _classify_runtime(data) for name, data in _messages(entry) if name == "execution_error"
    ]
    status = entry.get("status")
    if not diagnostics and isinstance(status, dict) and status.get("status_str") == "error":
        diagnostics.append(_diag("other", "ComfyUI reported an execution error."))
    return diagnostics


async def _draw(run: RenderRun, draw: int) -> RenderDraw:
    async with watch(run.report, draw, run.graph, run.client_id, run.client.base_url) as progress:
        pid = await _launch(run, draw, progress)
        if isinstance(pid, RenderDraw):
            return pid
        await progress.accept(pid)
        try:
            entry = await _wait(run, pid, progress)
        except RenderBlocked as blocked:
            run.ctx.queued(False)
            await run.report.finished(draw, "failed", {"prompt_id": pid}, blocked.diagnostics)
            return RenderDraw("failed", _blocks(blocked.diagnostics))
        run.ctx.queued(False)

    if entry is None:
        return await _halt(run, draw, pid)
    diagnostics = run.rejected + _runtime_diagnostics(entry)
    await progress.send("retrieving")
    collected = Collection()
    await _until_stop(run.ctx, _collect(run, draw, entry, collected), grace=run)
    diagnostics.extend(collected.rejected)
    facts = {
        "prompt_id": pid,
        "files": len(collected.files),
        "rejected": len(collected.rejected),
        "producers": collected.producers,
        "media": collected.media,
    }
    if reason := _halt_reason(run):
        await _late(run, draw, collected)
        reason.details["prompt_id"] = pid
        return RenderDraw("halted", halt=reason)
    if not collected.files and not diagnostics:
        if (collected.cached or run.assignment.controls.get("savers")) and all(
            s["node"] in _cached_nodes(entry) for s in run.assignment.controls.get("savers", [])
        ):
            run.notes.append(f"Draw {draw} was a cached repeat and produced no new sample.")
            return RenderDraw("cached")
        diagnostics.append(_diag("candidate", "The graph produced no saved output for this draw."))
    missing = [
        s["node"]
        for s in run.assignment.controls.get("savers", [])
        if s["node"] not in collected.producers.values()
    ]
    if missing:
        facts["missing_savers"] = missing
        diagnostics.extend(
            _diag("other", f"Saver {node} produced no fresh usable result.", node, node=node)
            for node in missing
        )
    for path, media in collected.files.items():
        await run.report.output(draw, path, media)
    outcome = "completed" if collected.files and not missing else "failed"
    await run.report.finished(draw, outcome, facts, diagnostics)
    return RenderDraw(
        outcome,
        blocking=outcome == "failed" and _blocks(diagnostics),
        stop_remaining=any(
            d.category in ("dependency", "infrastructure", "limit", "stop")
            for d in collected.rejected
        ),
    )


async def _halt(run: RenderRun, draw: int, pid: str) -> RenderDraw:
    category = "stop" if run.ctx.stop.is_set() else "limit"
    message = "Stop requested." if category == "stop" else "The deadline was reached."
    collected = Collection()
    cancelled, active = False, True
    try:
        async with asyncio.timeout_at(run.cancellation_deadline()):
            cancelled = await _cancel(run, pid)
            entry, active = await _settle(run, pid)
            if entry is not None:
                await _collect(run, draw, entry, collected)
    except TimeoutError:
        run.notes.append(f"Draw {draw} exceeded the cancellation grace period.")
    await _late(run, draw, collected)
    if active or not cancelled:
        run.notes.append(
            f"Draw {draw} (job {pid}) could not be confirmed cancelled; "
            "ComfyUI may still finish it. Local collection stopped."
        )
    diagnostic = _diag(category, message, prompt_id=pid)
    return RenderDraw("halted", halt=diagnostic)


def _halt_reason(run: RenderRun) -> Diagnostic | None:
    if _expired(run.ctx.deadline):
        return _diag("limit", "The execution deadline was reached.")
    if run.ctx.stop.is_set():
        return _diag("stop", "Stop requested during execution.")
    return None


# --- entry point ------------------------------------------------------------


async def execute(ctx: Context, assignment: Assignment, report: ExecuteReport) -> ExecutionResult:
    try:
        graph = json.loads(assignment.artifact.read_text())
        if not _is_graph(graph):
            raise ValueError("the API graph must be a JSON object")
    except (OSError, ValueError) as exc:
        diagnostic = _diag("candidate", f"The artifact is not readable API JSON: {exc}")
        await report.submitted(assignment.first_number, {"artifact": assignment.artifact.name})
        await report.finished(assignment.first_number, "failed", {"submitted": False}, [diagnostic])
        return ExecutionResult()

    if ctx.stop.is_set():
        return ExecutionResult(diagnostic=_diag("stop", "Stop requested before submission."))
    if issues := _controls_shape(assignment.controls):
        issue = issues[0]
        return ExecutionResult(
            diagnostic=_diag("candidate", f"{issue['field']}: {issue['message']}")
        )
    problems, frozen = seed_checks(graph, assignment.controls)
    if problems:
        return ExecutionResult(diagnostic=problems[0])
    base = str(ctx.settings.get("comfyui_url") or RENDER_DEFAULT_URL)
    try:
        media = SharedMedia(ctx.project_root, ctx.settings)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", assignment.output_scope):
            raise ValueError("Invalid managed output scope.")
        folder = media.output_dir / "Loam" / "managed" / assignment.output_scope
        if folder.resolve() != folder or (folder.exists() and not folder.is_dir()):
            raise ValueError("Unsafe managed output directory.")
        names = await asyncio.to_thread(
            media.bindings, graph, binding_map(assignment.controls), assignment.inputs
        )
    except ValueError as exc:
        return ExecutionResult(diagnostic=_diag("dependency", str(exc)))
    try:
        await _until_stop(
            ctx, verify_bindings(graph, assignment.controls, assignment.inputs, ctx.stop)
        )
    except BindingProblem as exc:
        return ExecutionResult(diagnostic=_diag(exc.category, str(exc), issue=exc.issue))
    if ctx.stop.is_set() or _expired(ctx.deadline):
        return ExecutionResult(
            diagnostic=_diag("stop" if ctx.stop.is_set() else "limit", "Stopped validating inputs.")
        )
    catalog = await _until_stop(ctx, object_info(base))
    if catalog is None:
        return ExecutionResult(
            diagnostic=_diag(
                "stop" if ctx.stop.is_set() else "limit", "Stopped checking installed writers."
            )
        )
    info, reason = catalog
    if info is None:
        return ExecutionResult(
            diagnostic=_diag("infrastructure", f"Cannot check writers: {reason}")
        )
    if not any(row["class_type"] in SAVER_KINDS for row in graph.values()):
        return ExecutionResult(diagnostic=_diag("candidate", "Add a routable managed saver."))
    for node, row in graph.items():
        kind = row["class_type"]
        if kind not in info:
            return ExecutionResult(
                diagnostic=_diag("dependency", f"Node {node} ({kind}) is not installed.")
            )
        if problem := writer_problem(row, info[kind]):
            return ExecutionResult(diagnostic=_diag("candidate", f"Node {node}: {problem}"))
        if kind in LOADER_WIDGETS:
            if node not in names:
                return ExecutionResult(diagnostic=_diag("candidate", f"Bind {kind} node {node}."))
            if path := frozen_loader_conflict(graph, assignment.controls, node, names[node]):
                return ExecutionResult(
                    diagnostic=_diag("candidate", f"Binding conflicts with frozen {path}.")
                )

    controls = [
        RenderControl(row["path"], row["policy"], row["start"])
        for row in assignment.controls.get("randomness", [])
        if row["path"] not in frozen
    ]
    notes: list[str] = []
    draws = list(range(assignment.first_number, assignment.first_number + assignment.count))
    if len(draws) > 1 and all(c.policy == "fixed" for c in controls):
        notes.append(
            f"Only one realization is possible: no randomness may vary, so 1 of "
            f"{len(draws)} requested draws was submitted."
        )
        draws = draws[:1]

    async with httpx.AsyncClient(
        trust_env=False, base_url=base, timeout=httpx.Timeout(30.0)
    ) as client:
        run = RenderRun(
            ctx,
            assignment,
            report,
            client,
            graph,
            controls,
            media,
            set(assignment.prior_outputs),
            names,
            notes=notes,
        )
        result = ExecutionResult()
        # One outstanding prompt keeps target queue time and Stop scoped to this assignment.
        index = 0
        completed = False
        for draw in draws:
            result.diagnostic = _halt_reason(run)
            if result.diagnostic:
                break
            exhausted = next(
                (c for c in controls if c.policy == "increment" and c.start + draw - 1 > MAX_SEED),
                None,
            )
            if exhausted:
                run.notes.append(
                    f"Draw {draw} would increment {exhausted.path} beyond the unsigned "
                    "64-bit seed range."
                )
                break
            index += 1
            outcome = await _draw(run, draw)
            if outcome.halt:
                result.diagnostic = outcome.halt
                break
            if outcome.stop_remaining or (outcome.blocking and not completed):
                break
            if outcome.outcome == "completed":
                completed = True
        skipped = len(draws) - index
        if skipped > 0 and not run.ctx.stop.is_set():
            run.notes.append(f"{skipped} requested draw(s) were not attempted.")
        elif skipped > 0:
            run.notes.append(f"Stopped before {skipped} requested draw(s) were submitted.")
    result.limitation = " ".join(run.notes) or None
    return result
