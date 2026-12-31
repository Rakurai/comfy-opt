"""Native ComfyUI execution of one Loam run (adapter call ``execute``).

One queued prompt is one draw. Submission, tracking, file retrieval and
targeted cancellation use ComfyUI's own HTTP API only.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import io
import json
import mimetypes
import secrets
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from jsonpointer import JsonPointer
from loam.adapter import Assignment, Bindings, Context, ExecuteReport, ExecutionResult
from loam.models import Diagnostic
from PIL import Image

from .progress import DrawProgress, watch
from .validate import _is_link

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
    client_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    restored: dict[str, str] | None = None
    rejected: list[Diagnostic] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class RenderDraw:
    outcome: str  # completed | failed | cached | halted
    blocking: bool = False
    halt: Diagnostic | None = None


def _diag(category: Any, message: str, subject: str | None = None, **details: Any) -> Diagnostic:
    return Diagnostic(category=category, message=message, subject=subject, details=details)


def _json(value: Object) -> str:
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def _expired(deadline: datetime | None) -> bool:
    return deadline is not None and datetime.now(deadline.tzinfo) >= deadline


def _plan(controls: Object) -> tuple[list[RenderControl], list[str]]:
    """Choose the randomness sources that may vary, honoring frozen values."""
    frozen = {str(p) for p in controls.get("frozen") or []}
    chosen: list[RenderControl] = []
    notes: list[str] = []
    for entry in controls.get("randomness") or []:
        path = str(entry.get("path", ""))
        policy = str(entry.get("policy", "fixed"))
        if policy not in ("increment", "random", "fixed"):
            continue
        if path in frozen:
            if policy != "fixed":
                notes.append(f"{path} is frozen and kept fixed despite policy {policy}.")
            continue
        chosen.append(RenderControl(path, policy, entry["start"]))
    return chosen, notes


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


async def _sleep(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)


async def _wait(run: RenderRun, pid: str, progress: DrawProgress) -> tuple[str, Object | None]:
    missing = 0
    flag: bool | None = None
    while True:
        if run.ctx.stop.is_set():
            return "stop", None
        if _expired(run.ctx.deadline):
            return "limit", None
        entry = await _history(run, pid)
        if entry is not None and _finished(entry):
            return "done", entry
        state = await _queue_state(run, pid)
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
        await _sleep(run.ctx.stop, RENDER_POLL_SECONDS)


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
    loop = asyncio.get_running_loop()
    end = loop.time() + RENDER_CANCEL_GRACE_SECONDS
    while True:
        try:
            entry = await _history(run, pid)
            if entry is not None and _finished(entry):
                return entry, False
            if await _queue_state(run, pid) is None:
                return None, False
        except RenderBlocked:
            return None, True
        if loop.time() >= end:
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


def _is_cached_repeat(entry: Object) -> bool:
    cached = _cached_nodes(entry)
    produced = {node for node, item in _iter_outputs(entry) if item.get("type") == "output"}
    return bool(produced) and produced <= cached


def _image_type(data: bytes) -> str | None:
    """Identify a usable image by its decoded contents, regardless of filename."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            return image.get_format_mimetype() or "application/octet-stream"
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


async def _fetch(
    run: RenderRun, draw: int, entry: Object, prefix: str = ""
) -> tuple[list[tuple[Path, str]], list[Diagnostic]]:
    files: list[tuple[Path, str]] = []
    rejected: list[Diagnostic] = []
    run.assignment.outputs_dir.mkdir(parents=True, exist_ok=True)
    cached = _cached_nodes(entry)
    for index, (node, item) in enumerate(_iter_outputs(entry)):
        if node in cached:
            run.notes.append(f"Draw {draw} omitted cached output from node {node}.")
            continue
        name = Path(str(item["filename"])).name
        if item.get("type", "output") != "output":
            continue  # temporary previews are not assigned outputs
        params = {
            "filename": name,
            "subfolder": str(item.get("subfolder", "")),
            "type": "output",
        }
        try:
            response = await _request(run.client, "GET", "/view", params=params)
        except RenderBlocked as blocked:
            rejected.extend(blocked.diagnostics)
            continue
        media = None
        if response.status_code != 200:
            problem = f"ComfyUI could not return the file (status {response.status_code})"
        elif not response.content:
            problem = "the output file is empty"
        else:
            media = await asyncio.to_thread(_image_type, response.content)
            problem = "the output cannot be decoded as an image"
        if media is None:
            rejected.append(_diag("other", f"Output {name} rejected: {problem}", node, file=name))
            continue
        path = run.assignment.outputs_dir / f"{prefix}{draw:04d}-{node}-{index}-{name}"
        await asyncio.to_thread(path.write_bytes, response.content)
        files.append((path, media))
    return files, rejected


# --- inputs -----------------------------------------------------------------


async def stage_images(
    client: httpx.AsyncClient, images: Object, inputs: Bindings
) -> dict[str, str]:
    """Upload each bound image under a node-specific, content-derived name."""
    values: dict[str, str] = {}
    for node, binding in images.items():
        bound = inputs.get(binding)
        path = bound[0] if isinstance(bound, list) and bound else bound
        if not isinstance(path, Path):
            raise RenderBlocked(
                [
                    _diag(
                        "dependency",
                        f"No input path was supplied for image binding {binding!r}.",
                        str(node),
                        binding=binding,
                        node=str(node),
                    )
                ]
            )
        try:
            data = await asyncio.to_thread(path.read_bytes)
        except OSError as exc:
            raise RenderBlocked(
                [
                    _diag(
                        "dependency",
                        f"File {path.name!r} for binding {binding!r} is missing or unreadable.",
                        str(node),
                        binding=binding,
                        node=str(node),
                        file=path.name,
                    )
                ]
            ) from exc
        name = f"comfy-opt-{node}-{hashlib.sha256(data).hexdigest()[:16]}{path.suffix.lower()}"
        media = mimetypes.guess_type(name)[0] or "application/octet-stream"
        response = await _request(
            client,
            "POST",
            "/upload/image",
            files={"image": (name, data, media)},
            data={"type": "input", "overwrite": "true"},
        )
        body = _json_body(response)
        if response.status_code != 200 or not isinstance(body, dict) or "name" not in body:
            raise RenderBlocked(
                [
                    _diag(
                        "infrastructure",
                        f"ComfyUI refused the upload for binding {binding!r}"
                        f" (status {response.status_code}).",
                        str(node),
                        status=response.status_code,
                    )
                ]
            )
        subfolder = str(body.get("subfolder") or "")
        values[str(node)] = f"{subfolder}/{body['name']}" if subfolder else str(body["name"])
    return values


async def _restore(run: RenderRun) -> dict[str, str]:
    """Stage the bound images once per run."""
    if run.restored is None:
        images = run.assignment.controls.get("images") or {}
        run.restored = await stage_images(run.client, images, run.assignment.inputs)
    return run.restored


def bind_images(graph: Object, values: dict[str, str]) -> None:
    for node, name in values.items():
        inputs = (graph.get(node) or {}).get("inputs")
        if not isinstance(inputs, dict) or "image" not in inputs:
            raise RenderBlocked(
                [
                    _diag(
                        "candidate",
                        f"Image loader node {node} has no image input.",
                        node,
                        node=node,
                    )
                ]
            )
        inputs["image"] = name


# --- one draw ---------------------------------------------------------------


def _save_image_inputs(graph: Object, bindings: dict[str, str]) -> dict[str, list[str]]:
    """Trace submitted links only. A path does not establish visual influence."""
    result: dict[str, list[str]] = {}
    for node, definition in graph.items():
        if definition["class_type"] != "SaveImage":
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
        if node["class_type"] == "SaveImage" and isinstance(
            node["inputs"].get("filename_prefix"), str
        ):
            node["inputs"]["filename_prefix"] = f"Loam/managed/{run.assignment.output_scope}/{key}"
    evidence: Object = {"draw": draw, "overrides": overrides}
    try:
        values = await _restore(run)
        bind_images(graph, values)
        evidence["uploads"] = values
        if values:
            evidence["save_image_inputs"] = _save_image_inputs(
                graph, run.assignment.controls["images"]
            )
        evidence["seeds"] = {item["path"]: item["value"] for item in overrides}
        evidence["output_scope"] = run.assignment.output_scope
        run.assignment.submitted_dir.mkdir(parents=True, exist_ok=True)
        name = f"draw-{draw:04d}.json"
        await asyncio.to_thread((run.assignment.submitted_dir / name).write_text, _json(graph))
        evidence["file"] = name
        if reason := _halt_reason(run):
            return RenderDraw("halted", halt=reason)
        await progress.send("submitting")
        response = await _request(
            run.client, "POST", "/prompt", json={"prompt": graph, "client_id": run.client_id}
        )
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
        if "file" not in evidence:
            evidence = {}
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
            verdict, entry = await _wait(run, pid, progress)
        except RenderBlocked as blocked:
            run.ctx.queued(False)
            await run.report.finished(draw, "failed", {"prompt_id": pid}, blocked.diagnostics)
            return RenderDraw("failed", _blocks(blocked.diagnostics))
        run.ctx.queued(False)

    if entry is None:
        return await _halt(run, draw, pid, verdict)
    status = entry.get("status")
    errored = isinstance(status, dict) and status.get("status_str") == "error"
    if not errored and _is_cached_repeat(entry):
        run.notes.append(
            f"Draw {draw} was a cached repeat of an earlier execution and produced no new sample."
        )
        return RenderDraw("cached")
    diagnostics = run.rejected + _runtime_diagnostics(entry)
    await progress.send("retrieving")
    files, rejected = await _fetch(run, draw, entry)
    diagnostics.extend(rejected)
    for path, media in files:
        await run.report.output(draw, path, media)
    if not files and not diagnostics:
        diagnostics.append(_diag("candidate", "The graph produced no saved output for this draw."))
    outcome = "completed" if files else "failed"
    facts = {"prompt_id": pid, "files": len(files), "rejected": len(rejected)}
    await run.report.finished(draw, outcome, facts, diagnostics)
    return RenderDraw(outcome, outcome == "failed" and _blocks(diagnostics))


async def _halt(run: RenderRun, draw: int, pid: str, verdict: str) -> RenderDraw:
    category = "stop" if verdict == "stop" else "limit"
    message = "Stop requested." if verdict == "stop" else "The deadline was reached."
    cancelled = await _cancel(run, pid)
    entry, active = await _settle(run, pid)
    kept = 0
    if entry is not None and not _is_cached_repeat(entry):
        files, _ = await _fetch(run, draw, entry, prefix="late-")
        kept = len(files)  # visible in the run directory, never reported or counted
    if kept:
        run.notes.append(
            f"Draw {draw} finished after cancellation; {kept} file(s) left unrecorded."
        )
    if active or not cancelled:
        run.notes.append(
            f"Draw {draw} (job {pid}) could not be confirmed cancelled; "
            "ComfyUI may still finish it. Local collection stopped."
        )
    diagnostic = _diag(category, message, prompt_id=pid)
    await run.report.finished(draw, "failed", {"prompt_id": pid}, [diagnostic])
    return RenderDraw("halted", halt=diagnostic)


def _halt_reason(run: RenderRun) -> Diagnostic | None:
    if run.ctx.stop.is_set():
        return _diag("stop", "Stop requested before all draws were submitted.")
    if _expired(run.ctx.deadline):
        return _diag("limit", "The deadline was reached before all draws were submitted.")
    return None


# --- entry point ------------------------------------------------------------


async def execute(ctx: Context, assignment: Assignment, report: ExecuteReport) -> ExecutionResult:
    try:
        graph = json.loads(assignment.artifact.read_text())
        if not isinstance(graph, dict):
            raise ValueError("the API graph must be a JSON object")
    except (OSError, ValueError) as exc:
        diagnostic = _diag("candidate", f"The artifact is not readable API JSON: {exc}")
        await report.submitted(assignment.first_number, {"artifact": assignment.artifact.name})
        await report.finished(assignment.first_number, "failed", {"submitted": False}, [diagnostic])
        return ExecutionResult()

    controls, notes = _plan(assignment.controls)
    draws = list(range(assignment.first_number, assignment.first_number + assignment.count))
    if len(draws) > 1 and all(c.policy == "fixed" for c in controls):
        notes.append(
            f"Only one realization is possible: no randomness may vary, so 1 of "
            f"{len(draws)} requested draws was submitted."
        )
        draws = draws[:1]

    base = str(ctx.settings.get("comfyui_url") or RENDER_DEFAULT_URL)
    async with httpx.AsyncClient(
        trust_env=False, base_url=base, timeout=httpx.Timeout(30.0)
    ) as client:
        run = RenderRun(ctx, assignment, report, client, graph, controls, notes=notes)
        result = ExecutionResult()
        # One outstanding prompt keeps target queue time and Stop scoped to this assignment.
        index = 0
        completed = False
        for draw in draws:
            result.diagnostic = _halt_reason(run)
            if result.diagnostic:
                break
            index += 1
            outcome = await _draw(run, draw)
            if outcome.halt or (outcome.blocking and not completed):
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
