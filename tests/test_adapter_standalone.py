"""R4, R5, R6, R7: `clo evaluate` through the adapter, against a scripted facade.

Optimus's `clo evaluate` calls the adapter's `run` and then `evaluate` on the target's current
state; it passes no output directory and no run identity. comfy-opt therefore mints a run id (or
takes one the consumer supplies in `COMFY_OPT_RUN_ID`), claims `<output_root>/evaluations/<id>`,
and reports the id in the evaluation's `details`. The output root is `platform_config.output_root`
and defaults to the target's gitignored `output/`.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from clo.cli.app import app as clo_app
from typer.testing import CliRunner

import comfy_opt.adapter
from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ERROR_CODES, ComfyOptError
from comfy_opt.core.platform_schemas import PlatformConfig
from tests.support.adapter import make_adapter, optimus_context
from tests.support.checks import SECRET, edit_surface, fresh_target, write_sidecar
from tests.support.models import ModelConnector
from tests.support.run_source import FakeRunSource

runner = CliRunner()


@pytest.fixture
def target(tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    return fresh_target(tmp_path)


def use(monkeypatch: pytest.MonkeyPatch, source: FakeRunSource) -> ModelConnector:
    connector = ModelConnector(source)
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", connector)
    return connector


def evaluate(target: Path) -> Any:
    return runner.invoke(clo_app, ["evaluate", "-d", str(target), "-o", "json"])


def runs(root: Path) -> list[Path]:
    directory = root / "evaluations"
    return sorted(directory.iterdir()) if directory.exists() else []


def set_platform_config(target: Path, **config: Any) -> None:
    path = target / "clo" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["platform_config"] = config
    path.write_text(json.dumps(manifest, indent=2) + "\n")


def test_clo_evaluate_scores_the_target_once_and_leaves_status_and_manifest(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "consumer-1")
    source = FakeRunSource()
    use(monkeypatch, source)

    result = evaluate(target)

    assert result.exit_code == 0, result.output
    evaluation = json.loads(result.stdout)
    assert evaluation["aggregate_metrics"] == {"placeholder_axis": 0.0, "weighted_blend": 0.0}
    assert evaluation["evaluator_version"] == "stub-1"
    assert evaluation["details"]["run_id"] == "consumer-1"
    run_dir = target / "output" / "evaluations" / "consumer-1"
    assert evaluation["details"]["run_dir"] == str(run_dir)
    status = json.loads((run_dir / "status.json").read_text())
    assert (status["layout_version"], status["run_id"], status["state"]) == (
        1,
        "consumer-1",
        "complete",
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert (manifest["layout_version"], manifest["state"]) == (1, "complete")
    [output] = manifest["replicas"][0]["outputs"]
    assert output["status"] == "scored"
    assert (run_dir / output["file"]).is_file()
    assert len(source.submitted) == 1


def test_a_run_with_no_supplied_id_mints_one_and_names_it_in_the_result(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, FakeRunSource())

    first, second = evaluate(target), evaluate(target)

    ids = [json.loads(r.stdout)["details"]["run_id"] for r in (first, second)]
    assert ids[0] != ids[1]
    assert [p.name for p in runs(target / "output")] == sorted(ids)


def test_a_reused_id_is_refused_the_second_time_and_the_first_run_is_untouched(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "once")
    source = FakeRunSource()
    use(monkeypatch, source)
    assert evaluate(target).exit_code == 0
    run_dir = target / "output" / "evaluations" / "once"
    before = {p.name: p.read_bytes() for p in run_dir.iterdir() if p.is_file()}

    again = evaluate(target)

    assert again.exit_code != 0
    assert isinstance(again.exception, ComfyOptError)
    assert again.exception.code == "run_id_reused"
    assert "run_id_reused" in ERROR_CODES
    assert {p.name: p.read_bytes() for p in run_dir.iterdir() if p.is_file()} == before
    assert len(source.submitted) == 1


def test_a_malformed_supplied_id_is_refused_before_anything_is_written(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "../escape")
    source = FakeRunSource()
    use(monkeypatch, source)

    result = evaluate(target)

    assert isinstance(result.exception, ComfyOptError)
    assert result.exception.code == "invalid_run_id"
    assert not (target / "output").exists()
    assert source.calls == []


def test_a_graph_comfyui_rejects_ends_failed_with_the_phase_and_no_scores(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "rejected")
    rejection = ComfyOptError("comfy_rejected", "ComfyUI rejected the workflow: bad ckpt")
    use(monkeypatch, FakeRunSource(faults={"submit": rejection}))

    result = evaluate(target)

    assert result.exit_code == 0, result.output
    evaluation = json.loads(result.stdout)
    assert evaluation["aggregate_metrics"] == {}
    assert evaluation["details"]["failure"]["phase"] == "submit"
    run_dir = target / "output" / "evaluations" / "rejected"
    status = json.loads((run_dir / "status.json").read_text())
    assert status["state"] == "failed"
    assert status["failure"]["phase"] == "submit"
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["state"] == "failed"
    [output] = manifest["replicas"][0]["outputs"]
    assert (output["status"], output["scores"], output["file"]) == ("missing", None, None)


def test_an_unreachable_comfyui_fails_the_run_before_submission_with_a_clear_error(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "down")
    source = FakeRunSource(faults={"check_reachable": ComfyUnreachableError("connection refused")})
    use(monkeypatch, source)

    result = evaluate(target)

    assert result.exit_code != 0
    assert isinstance(result.exception, ComfyUnreachableError)
    assert result.exception.code == "comfy_unreachable"
    assert source.submitted == []
    status = json.loads((target / "output" / "evaluations" / "down" / "status.json").read_text())
    assert status["state"] == "failed"
    assert status["failure"]["phase"] == "unreachable"


def test_the_assembled_graph_with_trusted_values_is_never_written_into_the_target(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit_surface(target, "prompts.yaml", lambda doc: doc["6"].update({"text": "a {{hero}}"}))
    write_sidecar(target, trusted_variables={"hero": SECRET})
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True)
    source = FakeRunSource()
    use(monkeypatch, source)

    result = evaluate(target)

    assert result.exit_code == 0, result.output
    assert source.submitted[0]["6"]["inputs"]["text"] == f"a {SECRET}"
    assert SECRET not in result.stdout
    for path in target.rglob("*"):
        if path.is_file() and ".git" not in path.parts and path.name != "goal.trusted.yaml":
            assert SECRET.encode() not in path.read_bytes(), path
    tracked = subprocess.run(
        ["git", "-C", str(target), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "output" not in tracked


def test_the_output_root_is_configurable_relative_to_the_target_or_absolute(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, FakeRunSource())
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "a")
    set_platform_config(target, output_root="results")
    assert evaluate(target).exit_code == 0
    absolute = tmp_path / "elsewhere"
    monkeypatch.setenv("COMFY_OPT_RUN_ID", "b")
    set_platform_config(target, output_root=str(absolute))
    assert evaluate(target).exit_code == 0

    assert (target / "results" / "evaluations" / "a" / "status.json").is_file()
    assert (absolute / "evaluations" / "b" / "status.json").is_file()
    assert not (target / "output").exists()


def test_the_run_timeout_comes_from_platform_config_with_a_default(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = FakeRunSource()
    use(monkeypatch, source)
    set_platform_config(target, run_timeout_s=123.5)
    assert evaluate(target).exit_code == 0
    set_platform_config(target)
    assert evaluate(target).exit_code == 0

    assert source.timeouts[0] == 123.5
    assert source.timeouts[1] == PlatformConfig().run_timeout_s
    assert PlatformConfig().run_timeout_s > 0


def load_adapter_for(target: Path) -> Any:
    from clo.adapters.registry import load_adapter

    context = optimus_context(target)
    return load_adapter(context.manifest, context.policy)


@pytest.mark.parametrize("bad", [0, -5, "soon"])
def test_a_timeout_that_is_not_a_positive_number_fails_the_adapter_load(
    target: Path, bad: Any
) -> None:
    from clo.adapters.registry import AdapterLoadError

    set_platform_config(target, run_timeout_s=30)
    load_adapter_for(target)
    set_platform_config(target, run_timeout_s=bad)

    with pytest.raises(AdapterLoadError, match="platform_config"):
        load_adapter_for(target)


def test_the_new_config_keys_load_and_a_misspelled_one_is_still_refused(target: Path) -> None:
    from clo.adapters.registry import AdapterLoadError

    set_platform_config(target, output_root="results", run_timeout_s=30)
    load_adapter_for(target)
    set_platform_config(target, output_roott="results")

    with pytest.raises(AdapterLoadError, match="platform_config"):
        load_adapter_for(target)


def test_comfyui_is_reached_at_the_url_the_scaffold_check_uses(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connector = use(monkeypatch, FakeRunSource())
    monkeypatch.setenv("COMFYUI_URL", "http://env:8188")
    assert evaluate(target).exit_code == 0
    set_platform_config(target, comfyui_url="http://config:9000")
    assert evaluate(target).exit_code == 0

    assert connector.urls == ["http://env:8188", "http://config:9000"]


def test_the_runner_output_is_strings_with_the_logs_on_stdout_and_exit_code_by_failure(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from clo.models.evaluation import ExecutionConfig

    ok_source = FakeRunSource(logs="line one")
    bad_source = FakeRunSource(
        logs=None, faults={"submit": ComfyOptError("comfy_rejected", "rejected")}
    )
    config = ExecutionConfig(policy_path=tmp_path / "p.yaml", trace_dir=tmp_path / "traces")
    manifest = optimus_context(target).manifest
    outputs = []
    for source in (ok_source, bad_source):
        adapter = make_adapter(ModelConnector(source))
        outputs.append(adapter.run(target, manifest, config))
    ok, bad = outputs

    assert (ok.exit_code, ok.stdout, ok.stderr) == (0, "line one", None)
    assert (bad.exit_code, bad.stdout) == (1, None)
    assert all(isinstance(v, str) for v in ok.artifacts.values())
    assert {"run", "replicas"} <= set(ok.artifacts) and "comfy_error" not in ok.artifacts
    assert json.loads(bad.artifacts["comfy_error"])["phase"] == "submit"


def test_comparable_output_is_the_runner_evidence_and_nothing_else(
    target: Path, tmp_path: Path
) -> None:
    from clo.models.evaluation import ExecutionConfig, RunnerOutput

    config = ExecutionConfig(policy_path=tmp_path / "p.yaml", trace_dir=tmp_path / "traces")
    manifest = optimus_context(target).manifest
    good = make_adapter(ModelConnector(FakeRunSource())).run(target, manifest, config)
    rejected = make_adapter(
        ModelConnector(FakeRunSource(faults={"submit": ComfyOptError("comfy_rejected", "x")}))
    ).run(target, manifest, config)
    adapter = make_adapter()

    assert adapter.has_comparable_output(good) is True
    assert adapter.has_comparable_output(rejected) is False
    with pytest.raises(ComfyOptError) as raised:
        adapter.has_comparable_output(RunnerOutput())
    assert raised.value.code == "internal_error"
