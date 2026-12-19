"""The real `clo start` and `clo optimize` with a scripted builder in place of the model.

The builder's model is a pure function of the request that Claude Agent SDK's bundled CLI sends to
a loopback stand-in for the Messages endpoint, so a run drives optimus's real loop, the real SDK
conversation and its real file tools with no model call and no outside traffic. The idea and the
turn protocol are those of optimus's own scripted runs: every prompt the loop sends begins
`CLO-TURN: <kind>`, and the structured reply is `hypothesis` after `opening`, `check` and `repair`
turns and `lesson` after `evaluation`. The n-th proposing turn of the t-th try writes the files
of `tries[t][n]` (path to content) with the `Read` and `Write` tools, the last step of a try and
the last try repeating, so the surface rules that decide what the builder may write apply to it.
"""

from __future__ import annotations

import _thread
import json
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml
from clo.cli.app import app as clo_app
from typer.testing import CliRunner, Result

from tests.support.targets import git

PROPOSING = ("opening", "check", "repair")
TURN = re.compile(r"^CLO-TURN: (\w+)", re.MULTILINE)
Body = dict[str, Any]
Block = dict[str, Any]


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _events(message_id: str, blocks: list[Block], stop_reason: str) -> list[tuple[str, Body]]:
    message: Body = {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "model": "stub-model",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 1},
    }
    events: list[tuple[str, Body]] = [
        ("message_start", {"type": "message_start", "message": message})
    ]
    for index, block in enumerate(blocks):
        if block["type"] == "text":
            start: Body = {"type": "text", "text": ""}
            delta: Body = {"type": "text_delta", "text": block["text"]}
        else:
            start = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        opened = {"type": "content_block_start", "index": index, "content_block": start}
        grown = {"type": "content_block_delta", "index": index, "delta": delta}
        events += [
            ("content_block_start", opened),
            ("content_block_delta", grown),
            ("content_block_stop", {"type": "content_block_stop", "index": index}),
        ]
    events += [
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                "usage": {"output_tokens": 10},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    return events


def _gateway(respond: Any) -> _Server:
    sent = {"count": 0}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: object) -> None:
            return

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("content-length", "0")))
            body: Body = json.loads(raw) if raw else {}
            if self.path.split("?")[0] == "/v1/messages/count_tokens":
                payload = json.dumps({"input_tokens": 100}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            blocks, stop_reason = respond(body)
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("connection", "close")
            self.end_headers()
            sent["count"] += 1
            for event, data in _events(f"msg_stub_{sent['count']:04d}", blocks, stop_reason):
                self.wfile.write(f"event: {event}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()
            self.close_connection = True

    return _Server(("127.0.0.1", 0), Handler)


def _kind(text: str) -> str:
    match = TURN.search(text)
    assert match is not None
    return match.group(1)


def _use(number: int, name: str, tool_input: Body) -> Block:
    return {"type": "tool_use", "id": f"toolu_{number}", "name": name, "input": tool_input}


def _text(message: Mapping[str, Any]) -> str | None:
    """The loop-authored text of a user message; `None` for a tool result or a reminder."""
    content = message["content"]
    if isinstance(content, str):
        return content
    if any(b.get("type") == "tool_result" for b in content):
        return None
    parts = [b["text"] for b in content if b.get("type") == "text"]
    return "\n".join(p for p in parts if not p.startswith("<system-reminder>")) or None


@dataclass
class ScriptedBuilder:
    """Plays `tries` and records the prompt of every turn as `(kind, text)`."""

    repo: Path
    tries: Sequence[Sequence[Mapping[str, str]]]
    turns: list[tuple[str, str]] = field(default_factory=list)

    def worktree(self) -> Path:
        (found,) = [p for p in (self.repo / ".clo-worktrees").iterdir() if (p / ".git").exists()]
        return found

    def respond(self, body: Body) -> tuple[list[Block], str]:
        if not body.get("tools"):
            return [{"type": "text", "text": "{}"}], "end_turn"
        messages: list[Body] = body["messages"]
        prompts = [(i, _text(m)) for i, m in enumerate(messages) if m["role"] == "user"]
        marked = [(i, t) for i, t in prompts if t is not None and TURN.search(t)]
        index, text = marked[-1]
        kind = _kind(text)
        after = messages[index + 1 :]
        if not after:
            self.turns.append((kind, text))
        made = [
            block
            for m in after
            if m["role"] == "assistant" and isinstance(m["content"], list)
            for block in m["content"]
            if block.get("type") == "tool_use"
        ]
        if any(block["name"] == "StructuredOutput" for block in made):
            return [{"type": "text", "text": "done"}], "end_turn"
        earlier = sum(1 for _, t in marked[:-1] if _kind(t) in PROPOSING)
        calls = self._calls(kind, earlier)
        if len(made) < len(calls):
            return [_use(len(messages), *calls[len(made)])], "tool_use"
        reply: Body = (
            {"lesson": "scripted lesson"}
            if kind == "evaluation"
            else {"hypothesis": "scripted hypothesis", "stop": False}
        )
        return [_use(len(messages), "StructuredOutput", reply)], "tool_use"

    def _calls(self, kind: str, earlier: int) -> list[tuple[str, Body]]:
        opened = sum(1 for k, _ in self.turns if k == "opening")
        if kind not in PROPOSING or not self.tries or opened == 0:
            return []
        steps = self.tries[min(opened, len(self.tries)) - 1]
        worktree = self.worktree()
        calls: list[tuple[str, Body]] = []
        for rel, content in steps[min(earlier, len(steps) - 1)].items():
            path = str(worktree / rel)
            if (worktree / rel).exists():
                calls.append(("Read", {"file_path": path}))
            calls.append(("Write", {"file_path": path, "content": content}))
        return calls


@contextmanager
def scripted_builder(
    repo: Path,
    tries: Sequence[Sequence[Mapping[str, str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[ScriptedBuilder]:
    """Point `clo` at a stand-in endpoint that plays `tries` on `repo`."""
    builder = ScriptedBuilder(repo, tries)
    server = _gateway(lambda body: builder.respond(body))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    for name, value in {
        "ANTHROPIC_BASE_URL": url,
        "ANTHROPIC_API_KEY": "stub-key-not-a-secret",
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }.items():
        monkeypatch.setenv(name, value)
    watchdog = threading.Timer(120, _thread.interrupt_main)
    watchdog.start()
    try:
        yield builder
    finally:
        watchdog.cancel()
        server.shutdown()
        server.server_close()


_runner = CliRunner()


def clo(*args: str) -> Result:
    return _runner.invoke(clo_app, list(args))


def start_project(tmp_path: Path, name: str = "demo") -> Path:
    """The real `clo start` on an empty directory."""
    repo = tmp_path / name
    repo.mkdir()
    result = clo("start", "--platform", "comfy-opt", "--project", name, "-d", str(repo))
    assert result.exit_code == 0, result.output
    return repo


def write_policy(path: Path, *, max_iterations: int = 1, **platform_policy: Any) -> Path:
    """An operator's policy file: the weighted blend, a small retry budget, and these
    `platform_policy` settings."""
    document = {
        "objective": {"primary_metric": "weighted_blend", "direction": "maximize"},
        "stop_conditions": {
            "max_iterations": max_iterations,
            "check_retry_cap": 2,
            "repair_attempts_cap": 1,
        },
        "platform_policy": platform_policy,
    }
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    return path


def change(repo: Path, instruction: str, *files: tuple[str, Path], branch: str = "work") -> Result:
    """`clo optimize --branch` with one instruction, on a branch made from main when missing and
    with each `(destination, source)` supplied as `--file`."""
    if branch not in git(repo, "branch", "--format=%(refname:short)").split():
        git(repo, "branch", branch, "main")
    supplied = [arg for dest, source in files for arg in ("--file", f"{dest}={source}")]
    return clo(
        "optimize", "-d", str(repo), "--branch", branch, "--instruction", instruction,
        "-o", "json", *supplied,
    )


def tip_files(repo: Path, branch: str = "work") -> list[str]:
    return git(repo, "ls-tree", "-r", "--name-only", branch).splitlines()
