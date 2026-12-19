"""R1, R3: what the adapter releases to the SDK carries no raw ComfyUI diagnostics.

Optimus forwards a failed candidate's `describe_runner_output` text to the conversation and
shows a `PlatformFailure` message and a scaffold finding to the operator. None of them may echo
log lines, server error prose, exception text or a URL's credentials. The values below are
synthetic. The run's own records (status file, retained log, the runner's `stdout`) keep the
diagnostic detail, and the released description still names the phase, code and failed node.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from clo.adapters.base_adapter import PlatformFailure
from clo.models.evaluation import ExecutionConfig, RunnerOutput

from comfy_opt.comfy_client import ComfyUnreachableError, ExecutionError, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from tests.support.adapter import make_adapter, optimus_context
from tests.support.checks import fresh_target
from tests.support.engine import approved
from tests.support.models import FakeModelSource, ModelConnector, sd15_installed
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")

LOG_SECRET = "SYNTH-LOG-SECRET-4471"
SERVER_PROSE = "SYNTH-SERVER-PROSE-9120 token=SYNTH-TOKEN-5530"
CREDENTIAL_URL = "http://operator:SYNTH-PASSWORD-7782@comfy.invalid:8188/api?key=SYNTH-QUERY-6603"
SENSITIVE = (
    LOG_SECRET,
    "SYNTH-SERVER-PROSE-9120",
    "SYNTH-TOKEN-5530",
    "SYNTH-PASSWORD-7782",
    "SYNTH-QUERY-6603",
    "operator",
)
LOGS = f"got prompt\nAuthorization: Bearer {LOG_SECRET}\nTraceback: boom"


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID"):
        monkeypatch.delenv(name, raising=False)
    return fresh_target(tmp_path)


def context(
    target: Path, tmp_path: Path, env: dict[str, str] | None = None
) -> ExecutionConfig:
    """The execution the engine would hand the platform for `target`, approved as it stands now by
    a service that answers, whatever fault the test then scripts for the run itself."""
    experiment_dir = target / "clo" / "output" / "run-1" / "exp-1"
    config = ExecutionConfig(
        policy_path=tmp_path / "policy.yaml",
        trace_dir=tmp_path / "traces",
        project_dir=target,
        run_id="run-1",
        experiment_id="exp-1",
        attempt_id="attempt-001",
        experiment_dir=experiment_dir,
        output_dir=experiment_dir / "attempt-001",
        env=env or {},
    )
    manifest = optimus_context(target).manifest
    preparer = make_adapter(ModelConnector(FakeRunSource()))
    return approved(preparer, target, manifest, config)


def execute(
    target: Path, config: ExecutionConfig, source: FakeRunSource
) -> tuple[RunnerOutput, str]:
    adapter = make_adapter(ModelConnector(source))
    output = adapter.run(target, optimus_context(target).manifest, config)
    assert not adapter.has_comparable_output(output)
    return output, adapter.describe_runner_output(output)


def assert_clean(text: str) -> None:
    leaked = [value for value in SENSITIVE if value in text]
    assert leaked == []


def test_a_runtime_failure_is_released_by_phase_code_and_node_without_the_raw_text(
    target: Path, tmp_path: Path
) -> None:
    error = ExecutionError("3", "KSampler", SERVER_PROSE, "OutOfMemoryError")
    source = FakeRunSource(outcome=RunOutcome("prompt-1", "error", error), logs=LOGS)
    config = context(target, tmp_path)

    output, released = execute(target, config, source)

    assert_clean(released)
    assert "runtime" in released and "OutOfMemoryError" in released and "3" in released
    assert LOG_SECRET in (output.stdout or "")
    assert config.output_dir is not None
    status = json.loads((config.output_dir / "status.json").read_text())
    assert SERVER_PROSE in status["failure"]["message"]
    retained = [p for p in config.output_dir.glob("*") if p.is_file()]
    assert any(LOG_SECRET in p.read_text(errors="ignore") for p in retained)


def test_a_rejected_graph_is_released_without_the_servers_prose(
    target: Path, tmp_path: Path
) -> None:
    rejection = ComfyOptError("comfy_rejected", SERVER_PROSE, {"node_errors": {"3": SERVER_PROSE}})
    source = FakeRunSource(faults={"submit": rejection}, logs=LOGS)

    _, released = execute(target, context(target, tmp_path), source)

    assert_clean(released)
    assert "submit" in released and "comfy_rejected" in released


@pytest.mark.parametrize(
    "exception_type", [f"Error: password={LOG_SECRET}", "x" * 500, "line one\nline two"]
)
def test_a_code_or_node_id_that_is_not_a_short_identifier_is_not_released(
    target: Path, tmp_path: Path, exception_type: str
) -> None:
    error = ExecutionError(f"3 {LOG_SECRET}", "KSampler", "failed", exception_type)
    source = FakeRunSource(outcome=RunOutcome("prompt-1", "error", error))

    _, released = execute(target, context(target, tmp_path), source)

    assert_clean(released)
    assert "x" * 100 not in released and "line two" not in released
    assert "runtime" in released


def test_a_failure_with_no_recorded_cause_is_still_a_usable_description(
    target: Path, tmp_path: Path
) -> None:
    source = FakeRunSource(file_bytes={"ComfyUI_00001_.png": b"not an image"}, logs=LOGS)

    _, released = execute(target, context(target, tmp_path), source)

    assert_clean(released)
    assert "decode" in released


def test_an_unreachable_comfyui_names_the_host_and_not_the_urls_credentials(
    target: Path, tmp_path: Path
) -> None:
    fault = ComfyUnreachableError(f"connection refused {SERVER_PROSE}")
    source = FakeRunSource(faults={"check_reachable": fault})
    config = context(target, tmp_path, {"COMFYUI_URL": CREDENTIAL_URL})
    adapter = make_adapter(ModelConnector(source))

    with pytest.raises(PlatformFailure) as raised:
        adapter.run(target, optimus_context(target).manifest, config)

    message = str(raised.value)
    assert_clean(message)
    assert "unreachable" in message.lower() and "comfy.invalid:8188" in message


def test_another_comfyui_error_is_released_as_its_code_alone(
    target: Path, tmp_path: Path
) -> None:
    fault = ComfyOptError("comfy_response_unrecognized", f"unreadable answer: {SERVER_PROSE}")
    source = FakeRunSource(faults={"check_reachable": fault})
    adapter = make_adapter(ModelConnector(source))

    with pytest.raises(PlatformFailure) as raised:
        adapter.run(target, optimus_context(target).manifest, context(target, tmp_path))

    assert_clean(str(raised.value))
    assert "comfy_response_unrecognized" in str(raised.value)


def test_a_failed_git_probe_does_not_release_its_stderr(target: Path, tmp_path: Path) -> None:
    config = context(target, tmp_path)
    (target / ".git").rename(target / "moved-git")  # no repository: `git rev-list` fails
    adapter = make_adapter(ModelConnector(FakeRunSource()))

    with pytest.raises(PlatformFailure) as raised:
        adapter.run(target, optimus_context(target).manifest, config)

    message = str(raised.value)
    assert "git_failed" in message
    assert str(target) not in message and "fatal" not in message.lower()


@pytest.mark.parametrize("reachability", ["unreachable", "other"])
def test_the_scaffold_probe_finding_carries_neither_credentials_nor_server_prose(
    target: Path, reachability: str
) -> None:
    fault: ComfyOptError = (
        ComfyUnreachableError(f"refused {SERVER_PROSE}")
        if reachability == "unreachable"
        else ComfyOptError("comfy_response_unrecognized", SERVER_PROSE)
    )
    connector = ModelConnector(FakeModelSource(sd15_installed(), down=fault))
    adapter = make_adapter(connector)

    [finding] = adapter.scaffold_check(
        target, optimus_context(target).manifest, {"COMFYUI_URL": CREDENTIAL_URL}
    )

    assert_clean(finding.message)
    assert "comfy.invalid:8188" in finding.message
    assert finding.category == fault.code


def test_a_run_id_refusal_stays_actionable_but_bounded_to_one_line() -> None:
    from comfy_opt.core.released_feedback import released_run_failure

    message = "Run id 'x" + "y" * 500 + "\nsecond line' is invalid."

    released = released_run_failure("invalid_run_id", message)

    assert released.startswith("Run id 'x") and len(released) <= 200 and "\n" not in released


GIT_STDERR = f"fatal: unable to access 'http://operator:SYNTH-PASSWORD-7782@git.invalid/{LOG_SECRET}'"


def assert_log_clean(caplog: pytest.LogCaptureFixture) -> None:
    """No captured record, whatever its logger or level, holds a synthetic sensitive value."""
    text = "\n".join(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in caplog.records)
    assert_clean(text)
    assert caplog.records


def test_a_scaffold_probe_failure_is_logged_by_code_without_the_raw_message(
    target: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    fault = ComfyOptError("comfy_response_unrecognized", f"{SERVER_PROSE} {CREDENTIAL_URL}")
    adapter = make_adapter(ModelConnector(FakeModelSource(sd15_installed(), down=fault)))

    adapter.scaffold_check(
        target, optimus_context(target).manifest, {"COMFYUI_URL": CREDENTIAL_URL}
    )

    assert_log_clean(caplog)
    assert "comfy_response_unrecognized" in caplog.text


def test_a_run_level_comfyui_error_is_logged_by_code_without_the_raw_message(
    target: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    fault = ComfyOptError("comfy_response_unrecognized", f"{SERVER_PROSE} {CREDENTIAL_URL}")
    source = FakeRunSource(faults={"check_reachable": fault}, logs=LOGS)
    adapter = make_adapter(ModelConnector(source))

    with pytest.raises(PlatformFailure):
        adapter.run(target, optimus_context(target).manifest, context(target, tmp_path))

    assert_log_clean(caplog)
    assert "comfy_response_unrecognized" in caplog.text


def test_a_runner_failure_is_logged_without_its_message_or_log_lines(
    target: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    error = ExecutionError("3", "KSampler", SERVER_PROSE, "OutOfMemoryError")
    source = FakeRunSource(outcome=RunOutcome("prompt-1", "error", error), logs=LOGS)

    execute(target, context(target, tmp_path), source)

    assert_log_clean(caplog)


def test_a_failed_git_probe_is_logged_without_its_stderr_or_path(
    target: Path,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level("DEBUG")
    config = context(target, tmp_path)
    failed = subprocess.CompletedProcess([], 128, stdout="", stderr=GIT_STDERR)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: failed)
    adapter = make_adapter(ModelConnector(FakeRunSource()))

    with pytest.raises(PlatformFailure):
        adapter.run(target, optimus_context(target).manifest, config)

    assert_log_clean(caplog)
    assert str(target) not in caplog.text
    assert "128" in caplog.text
