"""The shipped visual analyst: a chat-completions vision endpoint behind `MediaCritic`.

One call sends the system prompt, the goal's axes and elements, and the image inline, and asks for
a JSON answer under the view's strict schema. A transport fault retries after waits and a reply
that does not match the schema retries at once with the rejected answer fed back; the two budgets
are separate. Every attempt appends one line to the run directory's trust audit. This module makes
the analyst's own calls, outside optimus's `typed_call`, and imports no optimus type.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from comfy_opt.core.analysis import (
    AnalystMalformed,
    AnalystUnavailable,
    AnalystView,
    Critique,
    CritiqueInvalid,
    ViewItem,
    parse_critique,
    response_schema,
)
from comfy_opt.core.platform_schemas import RoleEndpoint
from comfy_opt.core.run_files import append_audit
from comfy_opt.evaluator import AnalystIdentity

PROMPT_VERSION = "analyst-1"
ANALYST_NAME = "chat-vision"
AUDIT_ROLE = "visual_analyst"
TRANSIENT_WAITS_S = (2.0, 4.0)
SCHEMA_RETRIES = 2
_PROMPT_FILE = ("skills", "system", "visual-analyst.md")

type Messages = list[dict[str, Any]]


class _Transient(Exception):
    """A fault of the endpoint or the transport; worth another try after a wait."""


class _Rejected(Exception):
    """An answer that does not match the view; carries the content to feed back."""

    def __init__(self, content: str, reason: str) -> None:
        super().__init__(reason)
        self.content = content


def _system_prompt() -> str:
    resource = resources.files("comfy_opt")
    for part in _PROMPT_FILE:
        resource = resource / part
    return resource.read_text(encoding="utf-8")


def _described(heading: str, items: tuple[ViewItem, ...]) -> list[str]:
    lines = [heading]
    lines.extend(f"- {i.name}: {i.description}" if i.description else f"- {i.name}" for i in items)
    return lines


def _user_text(view: AnalystView) -> str:
    lines = _described("Axes to score:", view.axes)
    if view.elements:
        lines += ["", *_described("Elements to look for:", view.elements)]
    return "\n".join(lines)


def _data_url(image: Path) -> str:
    data = image.read_bytes()
    with Image.open(image) as picture:
        mime = Image.MIME.get(picture.format or "", "application/octet-stream")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


class ChatVisionAnalyst:
    """A `MediaCritic` that asks an OpenAI-compatible chat-completions endpoint."""

    def __init__(
        self,
        endpoint: RoleEndpoint,
        api_key: str,
        *,
        tier: str,
        client: httpx.Client,
        audit_dir: Path,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._endpoint = endpoint
        self._key = api_key
        self._tier = tier
        self._client = client
        self._audit_dir = audit_dir
        self._sleep = sleep
        self.identity = AnalystIdentity(
            kind="pipeline",
            analyst=ANALYST_NAME,
            analyst_model=endpoint.model,
            analyst_prompt_version=PROMPT_VERSION,
        )

    def critique(self, image: Path, view: AnalystView) -> Critique:
        """The critique of `image` under `view`, or `AnalystUnavailable` or `AnalystMalformed`
        once the matching retry budget is spent."""
        messages: Messages = [
            {"role": "system", "content": _system_prompt()},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _user_text(view)},
                    {"type": "image_url", "image_url": {"url": _data_url(image)}},
                ],
            },
        ]
        transient = schema = 0
        while True:
            try:
                critique = self._attempt(messages, view)
            except _Transient as fault:
                self._audit("transient")
                if transient == len(TRANSIENT_WAITS_S):
                    raise AnalystUnavailable(
                        f"the analyst endpoint failed {transient + 1} times: {fault}"
                    ) from None
                (self._sleep or time.sleep)(TRANSIENT_WAITS_S[transient])
                transient += 1
            except _Rejected as rejected:
                self._audit("schema")
                if schema == SCHEMA_RETRIES:
                    raise AnalystMalformed(
                        f"the analyst answered {schema + 1} times without matching the "
                        f"schema: {rejected}"
                    ) from None
                schema += 1
                messages += [
                    {"role": "assistant", "content": rejected.content},
                    {
                        "role": "user",
                        "content": f"That answer was rejected: {rejected}. Answer again, "
                        "matching the schema exactly.",
                    },
                ]
            except BaseException:
                self._audit("other")
                raise
            else:
                self._audit("ok")
                return critique

    def _audit(self, outcome: str) -> None:
        append_audit(
            self._audit_dir,
            role=AUDIT_ROLE,
            endpoint=self._endpoint.base_url,
            tier=self._tier,
            outcome=outcome,
        )

    def _attempt(self, messages: Messages, view: AnalystView) -> Critique:
        body = {
            "model": self._endpoint.model,
            "temperature": 0,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "media_critique",
                    "strict": True,
                    "schema": response_schema(view),
                },
            },
        }
        url = f"{self._endpoint.base_url.rstrip('/')}/chat/completions"
        try:
            response = self._client.post(
                url, json=body, headers={"Authorization": f"Bearer {self._key}"}
            )
        except httpx.HTTPError as error:
            raise _Transient(type(error).__name__) from None
        if not response.is_success:
            raise _Transient(f"HTTP {response.status_code}")
        content = _content(response)
        try:
            return parse_critique(view, content)
        except CritiqueInvalid as error:
            raise _Rejected(content, str(error)) from None


def _content(response: httpx.Response) -> str:
    """The first choice's message content; a body that is no chat completion is transient and
    a message without text content is a rejected answer."""
    try:
        message = response.json()["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise _Transient("the reply is not a chat completion") from None
    if not isinstance(message, dict):
        raise _Transient("the reply is not a chat completion")
    content = message.get("content")
    if not isinstance(content, str):
        raise _Rejected("", "the reply has no content")
    return content
