"""A fake OpenAI-compatible vision endpoint behind httpx's mock transport.

It answers each chat-completion request from a script of replies. A valid answer is built from
the request's own response schema, naming exactly the axes and elements the schema requires, so a
test states only the scores and detections it cares about. Every request is kept, parsed, so a
test can read what the analyst was sent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx
import pytest

from comfy_opt.core.platform_schemas import ANALYST_KEY_ENV as ANALYST_KEY_ENV

ANALYST_URL = "http://local.example/v1"
ANALYST_MODEL = "local-model"
ANALYST_KEY = "local-key-value"

RATIONALE = "THE-ANALYST-RATIONALE-41d2"
NOTE = "THE-ANALYST-NOTE-41d2"
ISSUE = "THE-ANALYST-ISSUE-41d2"
TRAIT = "THE-ANALYST-TRAIT-41d2"
PRESSURE = "THE-ANALYST-PRESSURE-41d2"
ANALYST_TEXTS = (RATIONALE, NOTE, ISSUE, TRAIT, PRESSURE)

type Reply = Literal[
    "answer",
    "unreachable",
    "timeout",
    "http_500",
    "http_401",
    "not_a_completion",
    "not_json",
    "missing_axis",
    "score_out_of_range",
]


@dataclass
class FakeAnalystEndpoint:
    """Replies in order from `replies`, then with valid answers once they run out.

    A valid answer scores each axis from `scores` (default `score`) and detects each element from
    `detections` (default `detection`). `requests` holds every request body, parsed, and
    `headers` its headers, in order.
    """

    replies: list[Reply] = field(default_factory=list)
    score: float = 0.5
    detection: str = "present"
    scores: dict[str, float] = field(default_factory=dict)
    detections: dict[str, str] = field(default_factory=dict)
    requests: list[dict[str, Any]] = field(default_factory=list)
    headers: list[httpx.Headers] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)

    def client(self, timeout_s: float) -> httpx.Client:
        """What the adapter's `open_analyst_http` returns, addressed at this fake."""
        return httpx.Client(transport=httpx.MockTransport(self.handle), timeout=timeout_s)

    def handle(self, request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content)
        self.requests.append(body)
        self.headers.append(request.headers)
        self.urls.append(str(request.url))
        reply: Reply = self.replies.pop(0) if self.replies else "answer"
        if reply == "unreachable":
            raise httpx.ConnectError("connection refused", request=request)
        if reply == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        if reply == "http_500":
            return httpx.Response(500, json={"error": {"message": "server error"}})
        if reply == "http_401":
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        if reply == "not_a_completion":
            return httpx.Response(200, json={"unexpected": True})
        answer = self.answer(body)
        if reply == "missing_axis":
            answer["axes"].pop(next(iter(answer["axes"])))
        if reply == "score_out_of_range":
            first = next(iter(answer["axes"]))
            answer["axes"][first]["score"] = 1.5
        content = "this is not json" if reply == "not_json" else json.dumps(answer)
        return httpx.Response(200, json=completion(content))

    def answer(self, body: dict[str, Any]) -> dict[str, Any]:
        schema = body["response_format"]["json_schema"]["schema"]["properties"]
        return {
            "axes": {
                name: {"score": self.scores.get(name, self.score), "rationale": RATIONALE}
                for name in schema["axes"]["required"]
            },
            "elements": {
                name: {"detection": self.detections.get(name, self.detection), "note": NOTE}
                for name in schema["elements"]["required"]
            },
            "issues": [ISSUE],
            "positive_traits": [TRAIT],
            "improvement_pressure": PRESSURE,
        }

    def user_text(self, index: int = 0) -> str:
        """The text parts of the n-th request's user message, joined."""
        user = [m for m in self.requests[index]["messages"] if m["role"] == "user"][0]
        return "\n".join(part["text"] for part in user["content"] if part["type"] == "text")

    def image_urls(self, index: int = 0) -> list[str]:
        user = [m for m in self.requests[index]["messages"] if m["role"] == "user"][0]
        return [p["image_url"]["url"] for p in user["content"] if p["type"] == "image_url"]


def completion(content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
    }


def use_analyst(monkeypatch: pytest.MonkeyPatch, endpoint: FakeAnalystEndpoint) -> None:
    """Address the adapter's analyst at `endpoint`."""
    import comfy_opt.standalone_run

    monkeypatch.setattr(comfy_opt.standalone_run, "open_analyst_http", endpoint.client)


def analyst_config() -> dict[str, str]:
    """The `platform_policy.analyst` block: endpoint and model."""
    return {"base_url": ANALYST_URL, "model": ANALYST_MODEL}


def declare_evaluator_inputs(target: Path, *names: str) -> None:
    """Declare `names` as the evaluator's optional inputs, the way an operator does beside the
    analyst block; a value reaches the evaluator only through such a declaration."""
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    secrets = manifest.setdefault("secrets", {})
    evaluator = secrets.setdefault("evaluator", {})
    evaluator["optional"] = sorted({*evaluator.get("optional", []), *names})
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def configure_analyst(
    target: Path,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: FakeAnalystEndpoint | None = None,
    **config: Any,
) -> FakeAnalystEndpoint:
    """Give `target` the analyst in its policy and the declaration of its key, set the key in the
    environment, and answer from a fake. `config` adds `platform_config` settings."""
    from tests.support.checks import set_platform_policy

    set_platform_policy(target, analyst=analyst_config())
    if config:
        path = target / "clo" / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["platform_config"] = {**(manifest.get("platform_config") or {}), **config}
        path.write_text(json.dumps(manifest, indent=2) + "\n")
    declare_evaluator_inputs(target, ANALYST_KEY_ENV)
    monkeypatch.setenv(ANALYST_KEY_ENV, ANALYST_KEY)
    used = endpoint if endpoint is not None else FakeAnalystEndpoint()
    use_analyst(monkeypatch, used)
    return used
