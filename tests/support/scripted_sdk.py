"""A scripted experimenter for the installed optimus loop, with no model call and no network.

The Claude Agent SDK's bundled CLI is pointed at a loopback stub of the Messages protocol through
`ANTHROPIC_BASE_URL` with a synthetic key, so a run drives the real conversation, the real file
tools and the real permission scope. `ScriptedModel` is a pure function of the request it
receives: every prompt optimus sends begins with `CLO-TURN: <kind>`, and the model answers a
proposing turn (`opening`, `check`, `repair`) by writing the files its script names for that
turn, then returns the structured reply; it answers the `evaluation` turn with a lesson. An egress
trap stands behind the proxy variables so any other traffic is refused and recorded.

This is the adapter's own harness. It does not re-test the loop: it supplies the conversation the
adapter's hooks are exercised through. Optimus's `tests/scripted_run.py` is the reference for the
protocol; nothing here imports optimus's test modules.
"""

from __future__ import annotations

import _thread
import json
import re
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SYNTHETIC_KEY = "stub-key-not-a-secret"
HYPOTHESIS = "scripted hypothesis"
LESSON = "scripted lesson"
PROPOSING = ("opening", "check", "repair")

INHERITED = {
    "CLAUDECODE": "1",
    "CLAUDE_CODE_USE_BEDROCK": "1",
    "CLAUDE_CODE_USE_VERTEX": "1",
    "ANTHROPIC_MODEL": "inherited-model",
    "ANTHROPIC_AUTH_TOKEN": "inherited-token",
    "AWS_PROFILE": "inherited-profile",
}
"""What a developer's shell or an enclosing agent session may carry; the loop must not keep it."""

CLI_OWN_FETCH = {"raw.githubusercontent.com:443"}
"""What the bundled CLI itself tries to fetch beyond the model endpoint (it ignores the switch that
disables non-essential traffic). The trap refuses it, so nothing leaves; any other destination is
a failure."""

_TURN = re.compile(r"^CLO-TURN: (\w+)", re.MULTILINE)

Block = dict[str, object]
Body = dict[str, object]
Message = dict[str, object]
Files = Mapping[str, str]
Step = Callable[[Path], Files]
"""A proposing step: given the experiment's worktree as it stands, the files to write (relative
path to full text). It runs once per turn, before the first write."""


@dataclass(frozen=True)
class Turn:
    """One prompt optimus sent: the experiment, its kind and its text."""

    experiment_id: str
    kind: str
    text: str


@dataclass
class ScriptedModel:
    repo: Path
    steps: Mapping[str, list[Step]]
    turns: list[Turn] = field(default_factory=list)
    tool_errors: list[str] = field(default_factory=list)
    _files: dict[tuple[str, int], Files] = field(default_factory=dict)

    def respond(self, body: Body, _headers: dict[str, str]) -> tuple[list[Block], str]:
        messages = _messages(body)
        if not body.get("tools"):
            return [{"type": "text", "text": "{}"}], "end_turn"
        marked = [
            (i, text)
            for i, message in enumerate(messages)
            if message["role"] == "user"
            for text in [_prompt_text(message)]
            if text is not None and _TURN.search(text)
        ]
        assert marked, "a request carried no CLO-TURN prompt"
        last_index, text = marked[-1]
        kind = _kind(text)
        worktree = self._worktree()
        exp_id = f"exp-{worktree.name.rsplit('-exp-', 1)[1]}"
        after = messages[last_index + 1 :]
        self.tool_errors.extend(_tool_errors(after))
        if not after:
            self.turns.append(Turn(exp_id, kind, text))
        if _answered(after):
            return [{"type": "text", "text": "done"}], "end_turn"
        if kind == "evaluation":
            return [_structured(len(messages), {"lesson": LESSON})], "tool_use"
        ordinal = sum(1 for _, t in marked[:-1] if _kind(t) in PROPOSING)
        script = self.steps[exp_id]
        key = (exp_id, ordinal)
        if key not in self._files:
            self._files[key] = script[min(ordinal, len(script) - 1)](worktree)
        call = _next_write(self._files[key], worktree, after)
        if call is not None:
            return [call], "tool_use"
        reply = {"hypothesis": HYPOTHESIS, "stop": False}
        return [_structured(len(messages), reply)], "tool_use"

    def _worktree(self) -> Path:
        (worktree,) = [p for p in (self.repo / ".clo-worktrees").iterdir() if p.is_dir()]
        return worktree

    def turns_of(self, experiment_id: str) -> list[str]:
        return [t.kind for t in self.turns if t.experiment_id == experiment_id]

    def text_of(self, experiment_id: str, kind: str) -> list[str]:
        return [t.text for t in self.turns if t.experiment_id == experiment_id and t.kind == kind]


def _messages(body: Body) -> list[Message]:
    raw = body["messages"]
    assert isinstance(raw, list)
    return raw


def _prompt_text(message: Mapping[str, object]) -> str | None:
    """The text optimus authored in a user message, or `None` for a tool result or a reminder."""
    content = message["content"]
    if isinstance(content, str):
        return content
    assert isinstance(content, list)
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    parts = [
        str(b["text"])
        for b in content
        if isinstance(b, dict)
        and b.get("type") == "text"
        and not str(b["text"]).startswith("<system-reminder>")
    ]
    return "\n".join(parts) if parts else None


def _kind(text: str) -> str:
    match = _TURN.search(text)
    return match.group(1) if match else ""


def _blocks(after: list[Message], role: str) -> Iterator[dict[str, object]]:
    for message in after:
        content = message["content"]
        if message["role"] == role and isinstance(content, list):
            yield from (b for b in content if isinstance(b, dict))


def _tool_uses(after: list[Message]) -> list[dict[str, object]]:
    return [b for b in _blocks(after, "assistant") if b.get("type") == "tool_use"]


def _tool_errors(after: list[Message]) -> list[str]:
    return [
        str(b.get("content"))
        for b in _blocks(after, "user")
        if b.get("type") == "tool_result" and b.get("is_error")
    ]


def _answered(after: list[Message]) -> bool:
    return any(use["name"] == "StructuredOutput" for use in _tool_uses(after))


def _structured(count: int, reply: dict[str, object]) -> Block:
    return {
        "type": "tool_use",
        "id": f"toolu_stub_{count:04d}",
        "name": "StructuredOutput",
        "input": reply,
    }


def _next_write(files: Files, worktree: Path, after: list[Message]) -> Block | None:
    """The next `Read` or `Write` of the turn's files, or `None` once every file is written."""
    sequence: list[tuple[str, dict[str, object]]] = []
    for rel, text in files.items():
        target = str(worktree / rel)
        if (worktree / rel).exists():
            sequence.append(("Read", {"file_path": target}))
        sequence.append(("Write", {"file_path": target, "content": text}))
    done = [u for u in _tool_uses(after) if u["name"] in {"Read", "Write"}]
    if len(done) >= len(sequence):
        return None
    name, tool_input = sequence[len(done)]
    return {
        "type": "tool_use",
        "id": f"toolu_stub_{name.lower()}_{len(done)}",
        "name": name,
        "input": tool_input,
    }


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class StubGateway:
    """A loopback Messages-protocol server; `respond` returns a reply's blocks and stop reason."""

    def __init__(
        self,
        respond: Callable[[Body, dict[str, str]], tuple[list[Block], str]],
        on_error: Callable[[], None],
    ) -> None:
        self.requests: list[Body] = []
        self.unhandled: list[str] = []
        self.errors: list[str] = []
        self._lock = threading.Lock()
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args: object) -> None:
                return

            def _json(self, status: int, payload: dict[str, object]) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("content-length", "0")))
                path = self.path.split("?")[0]
                body: Body = json.loads(raw) if raw else {}
                if path == "/v1/messages":
                    headers = {k.lower(): v for k, v in self.headers.items()}
                    try:
                        blocks, stop = respond(body, headers)
                    except Exception as error:
                        gateway.errors.append(f"{type(error).__name__}: {error}")
                        on_error()
                        self._json(400, {"type": "error", "error": {"message": str(error)}})
                        return
                    with gateway._lock:
                        gateway.requests.append(body)
                        message_id = f"msg_stub_{len(gateway.requests):04d}"
                    self._reply(body, message_id, blocks, stop)
                elif path == "/v1/messages/count_tokens":
                    self._json(200, {"input_tokens": 100})
                else:
                    gateway.unhandled.append(f"POST {path}")
                    self._json(404, {"type": "error", "error": {"type": "not_found_error"}})

            def do_GET(self) -> None:
                gateway.unhandled.append(f"GET {self.path.split('?')[0]}")
                self._json(404, {"type": "error", "error": {"type": "not_found_error"}})

            def _reply(self, body: Body, message_id: str, blocks: list[Block], stop: str) -> None:
                model = str(body.get("model", "stub-model"))
                if not body.get("stream"):
                    payload = _message(message_id, model, blocks, stop)
                    self._json(200, payload)
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("connection", "close")
                self.end_headers()
                for event, data in _sse_events(message_id, model, blocks, stop):
                    self.wfile.write(f"event: {event}\ndata: {json.dumps(data)}\n\n".encode())
                self.wfile.flush()
                self.close_connection = True

        self._server = _Server(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def everything_sent(self) -> str:
        return "\n".join(json.dumps(request) for request in self.requests)


def _message(message_id: str, model: str, blocks: list[Block], stop: str) -> dict[str, object]:
    return {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": blocks,
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    }


def _sse_events(
    message_id: str, model: str, blocks: list[Block], stop: str
) -> list[tuple[str, dict[str, object]]]:
    start = _message(message_id, model, [], stop) | {"stop_reason": None}
    events: list[tuple[str, dict[str, object]]] = [
        ("message_start", {"type": "message_start", "message": start})
    ]
    for index, block in enumerate(blocks):
        if block["type"] == "text":
            opened: dict[str, object] = {"type": "text", "text": ""}
            delta: dict[str, object] = {"type": "text_delta", "text": block["text"]}
        else:
            opened = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        events += [
            (
                "content_block_start",
                {"type": "content_block_start", "index": index, "content_block": opened},
            ),
            (
                "content_block_delta",
                {"type": "content_block_delta", "index": index, "delta": delta},
            ),
            ("content_block_stop", {"type": "content_block_stop", "index": index}),
        ]
    events.append(
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 10},
            },
        )
    )
    events.append(("message_stop", {"type": "message_stop"}))
    return events


class EgressTrap:
    """A localhost proxy that refuses every request and records what was attempted."""

    def __init__(self) -> None:
        self.attempts: list[str] = []
        trap = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def _refuse(self) -> None:
                trap.attempts.append(f"{self.command} {self.path}")
                self.send_response(403)
                self.send_header("content-length", "0")
                self.end_headers()

            do_CONNECT = do_GET = do_POST = do_PUT = do_HEAD = _refuse  # noqa: N815

        self._server = _Server(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@dataclass
class ScriptedRun:
    gateway: StubGateway
    trap: EgressTrap
    model: ScriptedModel

    def assert_clean(self) -> None:
        """Nothing left the machine, the stub saw no unknown route, and no scripted call failed."""
        assert {a.split(" ", 1)[1] for a in self.trap.attempts} <= CLI_OWN_FETCH
        assert self.gateway.unhandled == []
        assert self.gateway.errors == []
        assert self.model.tool_errors == []


@contextmanager
def scripted_run(
    monkeypatch: pytest.MonkeyPatch,
    repo: Path,
    steps: Mapping[str, list[Step]],
    *,
    watchdog_seconds: float = 150,
) -> Iterator[ScriptedRun]:
    """Point the SDK's CLI at a stub that plays `steps` (experiment id to the steps of its
    proposing turns; the last repeats), with the environment a developer's shell may carry and
    the egress trap behind the proxy variables. A watchdog interrupts a run that outlives
    `watchdog_seconds`, so a defect fails the test instead of hanging the suite."""
    model = ScriptedModel(repo, steps)
    gateway = StubGateway(model.respond, _thread.interrupt_main)
    trap = EgressTrap()
    gateway.start()
    trap.start()
    settings = {
        **INHERITED,
        "ANTHROPIC_BASE_URL": gateway.url,
        "ANTHROPIC_API_KEY": SYNTHETIC_KEY,
        "HTTPS_PROXY": trap.url,
        "HTTP_PROXY": trap.url,
        "https_proxy": trap.url,
        "http_proxy": trap.url,
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    watchdog = threading.Timer(watchdog_seconds, _thread.interrupt_main)
    watchdog.start()
    try:
        yield ScriptedRun(gateway, trap, model)
    finally:
        watchdog.cancel()
        gateway.stop()
        trap.stop()
