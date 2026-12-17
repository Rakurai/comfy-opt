"""Helpers for the re-scoring tests: render a source run offline, then run `comfy-opt rescore`.

A source run is written by `clo evaluate` against a scripted ComfyUI and a fake analyst, so it
has the layout the real writer leaves. Before a re-score the process is made offline: any attempt
to reach ComfyUI or to open a real HTTP connection fails the test, so only the fake analyst
behind httpx's mock transport can answer.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, NoReturn

import httpx
import pytest
from typer.testing import CliRunner, Result

import comfy_opt.adapter
import comfy_opt.comfy_client
from comfy_opt.cli import CliDeps, app
from comfy_opt.comfy_client import ExecutionError, RunOutcome
from tests.support.analyst_endpoint import FakeAnalystEndpoint, configure_analyst, use_analyst
from tests.support.checks import add_node
from tests.support.fakes import Connector
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluated, use

runner = CliRunner()

FIXTURE_OLD_RUN = Path(__file__).parent.parent / "fixtures" / "run_written_by_main"
RUNTIME_TEXT = "THE-RUNTIME-TEXT-9c1e"
RESULT_KEYS = {
    "run_id",
    "run_dir",
    "state",
    "failure",
    "source_run",
    "aggregate_metrics",
    "constraints",
    "evidence_ref",
    "evaluator_version",
    "replica_count",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def go_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any attempt to open ComfyUI or to send a request over a real transport."""

    def refuse(*args: object, **kwargs: object) -> NoReturn:
        raise AssertionError("re-scoring reached outside the process")

    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", refuse)
    monkeypatch.setattr(comfy_opt.comfy_client.ComfyClient, "connect", refuse)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)


def two_images() -> FakeRunSource:
    """Four replicas whose outputs are two distinct images, each rendered twice."""
    names = [{"9": (f"{name}.png",)} for name in ("a", "a", "b", "b")]
    files = {"a.png": png_bytes(colour=(10, 10, 10)), "b.png": png_bytes(colour=(240, 240, 240))}
    return FakeRunSource(outputs_by_run=names, file_bytes=files)


def partial_source(target: Path) -> FakeRunSource:
    """Four replicas and three output slots each: node 9 renders, node 20 retains an image that
    does not decode, node 21 has no file, and the second replica's run errors."""
    for node_id in ("20", "21"):
        add_node(target, node_id, "SaveImage", {"filename_prefix": "x"})
    error = ExecutionError("3", "KSampler", RUNTIME_TEXT, "RuntimeError", False)
    outcomes = [RunOutcome("prompt-1", "success")] * 4
    outcomes[1] = RunOutcome("prompt-1", "error", error)
    return FakeRunSource(
        outcomes=outcomes,
        outputs={"9": ("good.png",), "20": ("truncated.png",), "21": ()},
        file_bytes={"truncated.png": png_bytes()[:24]},
    )


def source_endpoint() -> FakeAnalystEndpoint:
    return FakeAnalystEndpoint(
        scores={"adherence": 0.8, "realism": 0.4}, detections={"text": "absent"}
    )


def render(
    target: Path,
    monkeypatch: pytest.MonkeyPatch,
    source: FakeRunSource | None = None,
    *,
    run_id: str = "render-1",
    endpoint: FakeAnalystEndpoint | None = None,
) -> Path:
    """Run `clo evaluate` once under `run_id` and return the run directory it left."""
    monkeypatch.setenv("COMFY_OPT_RUN_ID", run_id)
    use(monkeypatch, source if source is not None else two_images())
    configure_analyst(target, monkeypatch, endpoint if endpoint is not None else source_endpoint())
    evaluation, _ = evaluated(target)
    return Path(evaluation["details"]["run_dir"])


def rescore(
    target: Path,
    source: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    run_id: str | None = None,
    endpoint: FakeAnalystEndpoint | None = None,
) -> Result:
    """Run `comfy-opt rescore <target> <source>` offline, answering the analyst from `endpoint`
    when one is given and otherwise from the one already in place."""
    if run_id is None:
        monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    else:
        monkeypatch.setenv("COMFY_OPT_RUN_ID", run_id)
    go_offline(monkeypatch)
    if endpoint is not None:
        use_analyst(monkeypatch, endpoint)
    comfyui = Connector(fail=AssertionError("re-scoring must not contact ComfyUI"))
    result = runner.invoke(
        app, ["rescore", str(target), str(source)], obj=CliDeps(connect=comfyui)
    )
    assert comfyui.urls == []
    return result


def succeeded(result: Result) -> dict[str, Any]:
    """The bare JSON result on stdout of a command that exited 0 with nothing on stderr."""
    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    payload: dict[str, Any] = json.loads(result.stdout)
    assert set(payload) == RESULT_KEYS
    return payload


def refused(result: Result, code: str) -> dict[str, Any]:
    """The structured error on stderr of a command that exited non-zero with nothing on stdout."""
    assert result.exit_code != 0, result.output
    assert result.stdout == ""
    error: dict[str, Any] = json.loads(result.stderr)
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code, error
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)
    return error


def manifest_of(run_dir: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((run_dir / "manifest.json").read_text())
    return document


def outputs_of(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for r in manifest["replicas"] for o in r["outputs"]]


def slots_of(manifest: dict[str, Any]) -> dict[tuple[int, str, int], dict[str, Any]]:
    """Each output keyed by (replica index, node id, output index)."""
    return {
        (
            o["identity"]["replica_index"],
            o["identity"]["node_id"],
            o["identity"]["output_index"],
        ): o
        for o in outputs_of(manifest)
    }


def tree(directory: Path) -> dict[str, bytes]:
    """Every file under `directory` by relative path, with its bytes."""
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


def run_names(target: Path, root: str = "output") -> list[str]:
    evaluations = target / root / "evaluations"
    return sorted(p.name for p in evaluations.iterdir()) if evaluations.exists() else []


def edit_manifest(run_dir: Path, change: Callable[[dict[str, Any]], None]) -> None:
    manifest = manifest_of(run_dir)
    change(manifest)
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))


def old_layout_run(destination: Path) -> Path:
    """A copy of the run `main` wrote before the evaluator pipeline, with the one decoded output's
    file on disk and its hash set to that file's."""
    shutil.copytree(FIXTURE_OLD_RUN, destination)
    data = png_bytes()
    file = destination / "outputs" / "replica-0" / "9-0" / "out.png"
    file.parent.mkdir(parents=True)
    file.write_bytes(data)

    def set_hash(manifest: dict[str, Any]) -> None:
        manifest["replicas"][0]["outputs"][0]["sha256"] = sha256(data)

    edit_manifest(destination, set_hash)
    return destination
