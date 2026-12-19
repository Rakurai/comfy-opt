"""The whole operation through the real `clo start` and `clo optimize --branch`.

A scripted builder stands in for the model, ComfyUI is the offline facade and the analyst a fake
endpoint, so a run drives optimus's real loop, conversation and file tools with no model call, no
render and no outside traffic. Each test starts a project with `clo start`, then asks for one
change or an experiment with the operator's files supplied by `--file`.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
import yaml
from clo.models.manifest import Manifest

import comfy_opt.adapter
from comfy_opt.adapter import starting_manifest
from tests.support.analyst_endpoint import (
    ANALYST_KEY,
    ANALYST_KEY_ENV,
    NOTE,
    PRESSURE,
    FakeAnalystEndpoint,
    analyst_config,
    use_analyst,
)
from tests.support.goals import goal_document
from tests.support.models import SD15, sd15_installed
from tests.support.offline_comfy import OfflineComfy, OfflineConnector
from tests.support.scripted_builder import (
    change,
    clo,
    scripted_builder,
    start_project,
    tip_files,
    write_policy,
)
from tests.support.targets import git
from tests.support.ui import FIXTURES

pytestmark = pytest.mark.usefixtures("isolated_git")

WORKFLOW = (FIXTURES / "t2i_api_expected.json").read_text()
SAMPLER_SEED = json.loads(WORKFLOW)["3"]["inputs"]["seed"]


@pytest.fixture
def connector(monkeypatch: pytest.MonkeyPatch) -> OfflineConnector:
    """The offline ComfyUI, with the SD 1.5 checkpoint installed, behind the adapter."""
    offline = OfflineConnector(OfflineComfy(sd15_installed()))
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", offline)
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", ANALYST_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    return offline


def operator_files(
    tmp_path: Path, *, goal: bool = True, tries: int = 1
) -> list[tuple[str, Path]]:
    """The operator's policy, with the analyst configured, and optionally a goal, as `--file`s."""
    policy = write_policy(
        tmp_path / "policy.yaml",
        max_iterations=tries,
        seed_replicas=2,
        analyst=analyst_config(),
    )
    files = [("clo/policy.yaml", policy)]
    if goal:
        (tmp_path / "goal.yaml").write_text(yaml.safe_dump(goal_document(), sort_keys=False))
        files.append(("goal.yaml", tmp_path / "goal.yaml"))
    return files


def analyst(monkeypatch: pytest.MonkeyPatch, *replies: str) -> FakeAnalystEndpoint:
    """A fake analyst the evaluator reaches with its key, answering `replies` first."""
    endpoint = FakeAnalystEndpoint(replies=list(replies))  # type: ignore[arg-type]
    monkeypatch.setenv(ANALYST_KEY_ENV, ANALYST_KEY)
    use_analyst(monkeypatch, endpoint)
    return endpoint


def trailer(repo: Path, name: str, branch: str = "work") -> str:
    message = git(repo, "log", "-1", "--format=%B", branch)
    return next(line.split(": ", 1)[1] for line in message.splitlines() if line.startswith(name))


def test_start_commits_only_the_manifest_the_adapter_bootstraps(
    tmp_path: Path, connector: OfflineConnector
) -> None:
    repo = start_project(tmp_path)

    assert git(repo, "ls-tree", "-r", "--name-only", "main").split() == ["clo/manifest.json"]
    assert git(repo, "rev-list", "--count", "main") == "1"
    assert git(repo, "status", "--porcelain") == ""
    committed = Manifest.model_validate_json(git(repo, "show", "main:clo/manifest.json"))
    assert committed == starting_manifest("demo")
    assert [entry.path for entry in committed.surface] == ["workflow.json"]
    assert committed.secrets.evaluator.optional == [ANALYST_KEY_ENV]
    assert "clo/output/" in (repo / ".git" / "info" / "exclude").read_text()
    assert connector.urls == []


def test_a_created_workflow_is_committed_with_its_output_and_score(
    tmp_path: Path, connector: OfflineConnector, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = analyst(monkeypatch)
    repo = start_project(tmp_path)

    with scripted_builder(repo, [[{"workflow.json": WORKFLOW}]], monkeypatch) as builder:
        result = change(repo, "a lighthouse at dusk", *operator_files(tmp_path))

    assert result.exit_code == 0, result.output
    assert tip_files(repo) == ["clo/manifest.json", "clo/policy.yaml", "goal.yaml", "workflow.json"]
    assert git(repo, "show", "work:workflow.json") == WORKFLOW.strip()
    assert trailer(repo, "CLO-Outcome") == "measured"
    assert float(trailer(repo, "CLO-Primary-After")) == pytest.approx(0.5)
    output = repo / "clo" / "output" / trailer(repo, "CLO-Output-Dir")
    assert (output / "manifest.json").is_file()
    assert list(output.rglob("*.png"))
    assert git(repo, "status", "--porcelain") == ""
    assert endpoint.requests
    opening = builder.turns[0][1]
    assert "workflow.json" in opening
    assert f"CheckpointLoaderSimple.ckpt_name: {SD15}" in opening


def test_a_supplied_api_workflow_is_the_starting_point(
    tmp_path: Path, connector: OfflineConnector, monkeypatch: pytest.MonkeyPatch
) -> None:
    analyst(monkeypatch)
    repo = start_project(tmp_path)
    supplied = tmp_path / "api.json"
    supplied.write_text(WORKFLOW)
    edited = json.loads(WORKFLOW)
    edited["6"]["inputs"]["text"] = "a lighthouse at dusk"

    with scripted_builder(repo, [[{"workflow.json": json.dumps(edited)}]], monkeypatch):
        result = change(
            repo, "a lighthouse at dusk", *operator_files(tmp_path), ("workflow.json", supplied)
        )

    assert result.exit_code == 0, result.output
    committed = json.loads(git(repo, "show", "work:workflow.json"))
    assert committed["6"]["inputs"]["text"] == "a lighthouse at dusk"
    assert {k: v for k, v in committed.items() if k != "6"} == {
        k: v for k, v in json.loads(WORKFLOW).items() if k != "6"
    }
    first = connector.comfy.submitted[0]
    assert first["3"]["inputs"]["seed"] == SAMPLER_SEED
    assert first["6"]["inputs"]["text"] == "a lighthouse at dusk"


def test_feedback_reaches_the_next_tries_opening_turn(
    tmp_path: Path, connector: OfflineConnector, monkeypatch: pytest.MonkeyPatch
) -> None:
    analyst(monkeypatch)
    repo = start_project(tmp_path)
    git(repo, "branch", "work", "main")
    second = json.loads(WORKFLOW)
    second["6"]["inputs"]["text"] = "a different prompt"
    tries = [[{"workflow.json": WORKFLOW}], [{"workflow.json": json.dumps(second)}]]
    files = operator_files(tmp_path, tries=2)
    supplied = [arg for dest, source in files for arg in ("--file", f"{dest}={source}")]

    with scripted_builder(repo, tries, monkeypatch) as builder:
        result = clo("optimize", "-d", str(repo), "--branch", "work", "-o", "json", *supplied)

    assert result.exit_code == 0, result.output
    evaluation = next(text for kind, text in builder.turns if kind == "evaluation")
    assert "Evaluator feedback: Image 1 (blend 0.50):" in evaluation
    openings = [text for kind, text in builder.turns if kind == "opening"]
    assert len(openings) == 2
    assert "evaluator feedback: Image 1 (blend 0.50):" in openings[1]
    assert PRESSURE in openings[1] and NOTE not in openings[0]


@pytest.mark.parametrize("case", ["no goal", "analyst unreachable"])
def test_a_change_without_a_goal_or_with_an_unreachable_analyst_commits_its_images_unscored(
    case: str, tmp_path: Path, connector: OfflineConnector, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "sleep", lambda _: None)
    replies = ["unreachable"] * 20 if case == "analyst unreachable" else []
    endpoint = analyst(monkeypatch, *replies)
    repo = start_project(tmp_path)

    with scripted_builder(repo, [[{"workflow.json": WORKFLOW}]], monkeypatch):
        result = change(repo, "a lighthouse", *operator_files(tmp_path, goal=case != "no goal"))

    assert result.exit_code == 0, result.output
    assert trailer(repo, "CLO-Outcome") == "unscored"
    output = repo / "clo" / "output" / trailer(repo, "CLO-Output-Dir")
    assert list(output.rglob("*.png"))
    assert git(repo, "show", "work:workflow.json") == WORKFLOW.strip()
    if case == "no goal":
        assert endpoint.requests == []
    else:
        assert json.loads(result.stdout)["scoring_error"]
