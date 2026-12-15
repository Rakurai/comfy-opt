"""R3: the per-call audit record never claims success for a call that did not succeed, and a
missing key variable at call time raises `internal_error` without writing a key anywhere."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from clo.llm import StructuredOutputError, TransientCallError
from pydantic import BaseModel

import comfy_opt.adapter as adapter_module
from comfy_opt.adapter import ComfyRoleRunner
from comfy_opt.core.errors import ComfyOptError
from tests.support.optimize import FRONTIER_KEY_ENV, role_endpoints


class Reply(BaseModel):
    text: str


def context(output_dir: Path) -> Any:
    return SimpleNamespace(
        manifest=SimpleNamespace(platform_config={"role_endpoints": role_endpoints()}),
        policy=SimpleNamespace(
            stop_conditions=SimpleNamespace(schema_retry_cap=1, transient_retry_cap=1)
        ),
        output_dir=output_dir,
    )


def call(ctx: Any) -> Reply:
    runner = ComfyRoleRunner("experiment_planner", "frontier")
    return asyncio.run(runner.run_role("i", "p", [], Reply, ctx))


def records(output_dir: Path) -> list[dict[str, str]]:
    text = (output_dir / "trust_audit.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines()]


def stub_typed_call(monkeypatch: pytest.MonkeyPatch, outcome: object) -> None:
    async def fake(**_: Any) -> Reply:
        if isinstance(outcome, BaseException):
            raise outcome
        return Reply(text="x")

    monkeypatch.setattr(adapter_module, "typed_call", fake)


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (None, "ok"),
        (TransientCallError("down"), "transient"),
        (StructuredOutputError("bad"), "schema"),
        (RuntimeError("other failure"), "other"),
        (asyncio.CancelledError(), "other"),
    ],
    ids=["success", "transient", "schema", "other error", "cancellation"],
)
def test_the_record_matches_how_the_call_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raised: BaseException | None, expected: str
) -> None:
    monkeypatch.setenv(FRONTIER_KEY_ENV, "KEYVALUE")
    stub_typed_call(monkeypatch, raised)

    if raised is None:
        call(context(tmp_path))
    else:
        with pytest.raises(type(raised)):
            call(context(tmp_path))

    [record] = records(tmp_path)
    assert record["outcome"] == expected
    assert set(record) == {"role", "endpoint", "endpoint_tier", "outcome"}


def test_a_missing_key_variable_raises_internal_error_and_writes_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(FRONTIER_KEY_ENV, raising=False)
    stub_typed_call(monkeypatch, None)

    with pytest.raises(ComfyOptError) as raised:
        call(context(tmp_path))

    assert raised.value.code == "internal_error"
    assert FRONTIER_KEY_ENV in raised.value.message
    for path in tmp_path.rglob("*"):
        assert "KEYVALUE" not in path.read_text() if path.is_file() else True
