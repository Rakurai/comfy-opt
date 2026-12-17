"""E8, E10: the shipped analyst's calls to an OpenAI-compatible vision endpoint.

The endpoint is faked behind httpx's mock transport, the seam the test standards name for the
vision-model client. Each request is one call with one audit line; a transport failure retries
twice after waits of 2 and 4 seconds, a schema failure retries twice at once with the error fed
back, and the two budgets are separate.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest
from comfy_opt.core.analysis import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
    AnalystMalformed,
    AnalystUnavailable,
    AnalystView,
    ViewItem,
)
from comfy_opt.vision_analyst import (  # type: ignore[import-not-found, import-untyped, unused-ignore]
    ChatVisionAnalyst,
)

from comfy_opt.core.platform_schemas import RoleEndpoint
from comfy_opt.evaluator import AnalystIdentity
from tests.support.analyst_endpoint import (
    ANALYST_TEXTS,
    FakeAnalystEndpoint,
    Reply,
    audit_lines,
)
from tests.support.checks import SECRET
from tests.support.png import png_bytes

URL = "http://local.example/v1"
MODEL = "local-model"
KEY_ENV = "TEST_LOCAL_KEY"
KEY = "local-key-value"
VIEW = AnalystView(
    axes=(
        ViewItem(name="adherence", description=SECRET),
        ViewItem(name="realism", description="x"),
    ),
    elements=(
        ViewItem(name="apple", description="A red apple"),
        ViewItem(name="text", description=None),
    ),
)


class Harness:
    def __init__(self, tmp_path: Path, endpoint: FakeAnalystEndpoint) -> None:
        self.endpoint = endpoint
        self.audit_dir = tmp_path / "run"
        self.audit_dir.mkdir()
        self.image = tmp_path / "out.png"
        self.image.write_bytes(png_bytes())
        self.sleeps: list[float] = []
        self.analyst = ChatVisionAnalyst(
            RoleEndpoint(base_url=URL, model=MODEL, api_key_env=KEY_ENV),
            KEY,
            tier="local",
            client=endpoint.client(120.0),
            audit_dir=self.audit_dir,
            sleep=self.sleeps.append,
        )

    def critique(self) -> Any:
        return self.analyst.critique(self.image, VIEW)

    def outcomes(self) -> list[str]:
        return [line["outcome"] for line in audit_lines(self.audit_dir)]


def harness(tmp_path: Path, *replies: Reply, **fake: Any) -> Harness:
    return Harness(tmp_path, FakeAnalystEndpoint(replies=list(replies), **fake))


def test_one_call_sends_the_image_inline_with_the_view_schema_and_key(tmp_path: Path) -> None:
    h = harness(tmp_path, scores={"adherence": 0.8, "realism": 0.3}, detections={"text": "absent"})

    critique = h.critique()

    [url] = h.endpoint.urls
    assert url == f"{URL}/chat/completions"
    assert h.endpoint.headers[0]["authorization"] == f"Bearer {KEY}"
    body = h.endpoint.requests[0]
    assert body["model"] == MODEL
    assert h.endpoint.image_urls() == [
        "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
    ]
    response_format = body["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    schema = response_format["json_schema"]["schema"]
    assert schema["properties"]["axes"]["required"] == ["adherence", "realism"]
    assert schema["properties"]["elements"]["required"] == ["apple", "text"]
    scores = {name: finding.score for name, finding in critique.axes.items()}
    assert scores == {"adherence": 0.8, "realism": 0.3}
    assert {name: e.detection for name, e in critique.elements.items()} == {
        "apple": "present",
        "text": "absent",
    }
    assert h.outcomes() == ["ok"]


def test_the_request_carries_the_views_names_and_descriptions(tmp_path: Path) -> None:
    h = harness(tmp_path)

    h.critique()

    text = h.endpoint.user_text()
    for expected in ("adherence", SECRET, "realism", "apple", "A red apple", "text"):
        assert expected in text


def test_the_identity_names_the_implementation_model_and_prompt_version(tmp_path: Path) -> None:
    assert harness(tmp_path).analyst.identity == AnalystIdentity(
        kind="pipeline",
        analyst="chat-vision",
        analyst_model=MODEL,
        analyst_prompt_version="analyst-1",
    )


@pytest.mark.parametrize(
    "failure", ["unreachable", "timeout", "http_500", "http_401", "not_a_completion"]
)
def test_a_transient_failure_retries_twice_with_backoff_then_is_unavailable(
    tmp_path: Path, failure: Reply
) -> None:
    h = harness(tmp_path, failure, failure, failure)

    with pytest.raises(AnalystUnavailable):
        h.critique()

    assert len(h.endpoint.requests) == 3
    assert h.sleeps == [2.0, 4.0]
    assert h.outcomes() == ["transient"] * 3


def test_a_transient_failure_that_recovers_returns_the_critique(tmp_path: Path) -> None:
    h = harness(tmp_path, "unreachable", score=0.6)

    critique = h.critique()

    assert critique.axes["adherence"].score == 0.6
    assert h.sleeps == [2.0]
    assert h.outcomes() == ["transient", "ok"]


def test_a_malformed_answer_retries_twice_with_the_error_fed_back_then_is_malformed(
    tmp_path: Path,
) -> None:
    h = harness(tmp_path, "not_json", "missing_axis", "score_out_of_range")

    with pytest.raises(AnalystMalformed):
        h.critique()

    assert len(h.endpoint.requests) == 3
    assert h.sleeps == []
    assert h.outcomes() == ["schema"] * 3
    first, second, third = (r["messages"] for r in h.endpoint.requests)
    assert len(second) == len(first) + 2 and len(third) == len(second) + 2
    assert second[: len(first)] == first
    assert second[-2]["role"] == "assistant"
    assert second[-2]["content"] == "this is not json"
    assert second[-1]["role"] == "user"


def test_the_transport_and_schema_budgets_are_separate(tmp_path: Path) -> None:
    h = harness(tmp_path, "unreachable", "not_json", "unreachable", "not_json")

    h.critique()

    assert h.outcomes() == ["transient", "schema", "transient", "schema", "ok"]
    assert h.sleeps == [2.0, 4.0]


def test_audit_lines_name_role_endpoint_tier_and_outcome_and_hold_no_content(
    tmp_path: Path,
) -> None:
    h = harness(tmp_path, "not_json")

    h.critique()

    lines = audit_lines(h.audit_dir)
    assert lines == [
        {"role": "visual_analyst", "endpoint": URL, "endpoint_tier": "local", "outcome": "schema"},
        {"role": "visual_analyst", "endpoint": URL, "endpoint_tier": "local", "outcome": "ok"},
    ]
    text = (h.audit_dir / "trust_audit.jsonl").read_text()
    for content in (KEY, SECRET, *ANALYST_TEXTS):
        assert content not in text
