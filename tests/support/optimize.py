"""Helpers for tests that drive a whole `clo optimize` chain offline.

ComfyUI is a scripted facade handed to the adapter's connect seam, and the models are mocked at
optimus's client boundary (`clo.role_runner.get_openai_client`), so no real model is called. The
chain runs on real git in a temporary directory against an imported target, through optimus's
own CLI, so the tests see what a live chain would leave: the commits, the output directory, the
working tree and which endpoint each role was given.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml
from typer.testing import CliRunner

from tests.support.checks import fresh_target
from tests.support.models import ModelConnector
from tests.support.run_source import FakeRunSource
from tests.support.targets import commit_all

FRONTIER_URL = "http://frontier.example/v1"
FRONTIER_MODEL = "frontier-model"
FRONTIER_KEY_ENV = "TEST_FRONTIER_KEY"
FRONTIER_KEY = "frontier-key-value"
LOCAL_URL = "http://local.example/v1"
LOCAL_MODEL = "local-model"
LOCAL_KEY_ENV = "TEST_LOCAL_KEY"
LOCAL_KEY = "local-key-value"

PLANNER = "experiment-planner"
PROPOSER = "patch-proposer"
SUCCESS = "success-evaluator"
FAILURE = "failure-evaluator"

HYPOTHESIS = "More steps clean up the image"
LESSON = "Raising the step count gave a visibly cleaner result."
SUCCESS_SUMMARY = "The cleaner result held across the axis."
DIAGNOSIS = "The run did not produce an image."


def role_endpoints() -> dict[str, Any]:
    return {
        "frontier": {
            "base_url": FRONTIER_URL,
            "model": FRONTIER_MODEL,
            "api_key_env": FRONTIER_KEY_ENV,
        },
        "local": {"base_url": LOCAL_URL, "model": LOCAL_MODEL, "api_key_env": LOCAL_KEY_ENV},
    }


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def configure_target(
    target: Path,
    *,
    endpoints: dict[str, Any] | None,
    max_iterations: int = 1,
    ignore: tuple[str, ...] = (),
    customize: Callable[[Path], None] | None = None,
) -> None:
    """Write the manifest's `platform_config` and the policy's caps, then commit everything.

    Retries are off so a failing call fails at once. `ignore` appends lines to `.gitignore`, and
    `customize` runs last, before the commit, to edit any other file the test needs.
    """
    manifest_path = target / "clo" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    config: dict[str, Any] = {}
    if endpoints is not None:
        config["role_endpoints"] = endpoints
    manifest["platform_config"] = config
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    policy_path = target / "clo" / "policy.yaml"
    policy = yaml.safe_load(policy_path.read_text())
    policy["stop_conditions"] = {
        "max_iterations": max_iterations,
        "transient_retry_cap": 0,
        "schema_retry_cap": 0,
    }
    policy_path.write_text(yaml.safe_dump(policy, sort_keys=False))
    if ignore:
        with (target / ".gitignore").open("a") as handle:
            handle.write("".join(f"{line}\n" for line in ignore))
    if customize is not None:
        customize(target)
    commit_all(target)


def chain_target(tmp_path: Path, **kwargs: Any) -> Path:
    """An imported target configured for one iteration with both tiers' endpoints, committed."""
    target = fresh_target(tmp_path)
    kwargs.setdefault("endpoints", role_endpoints())
    configure_target(target, **kwargs)
    return target


@dataclass(frozen=True)
class ModelCall:
    """One client the chain built for an agent: its name, what it was addressed with, and the
    prompt it was given."""

    agent: str
    deployment: str
    endpoint: Any
    prompt: str


@dataclass
class FakeModels:
    """The mocked model boundary: answers each role from a fixed value and records every call.

    `raises` makes a role's call fail; `before_answer` runs a side effect, such as the proposer
    editing the worktree, when the role is asked.
    """

    answers: dict[str, Any]
    raises: dict[str, Exception] = field(default_factory=dict)
    before_answer: dict[str, Callable[[], None]] = field(default_factory=dict)
    calls: list[ModelCall] = field(default_factory=list)

    def agents(self) -> list[str]:
        return [call.agent for call in self.calls]

    def prompts(self, agent: str) -> list[str]:
        return [call.prompt for call in self.calls if call.agent == agent]

    def endpoint_of(self, agent: str) -> Any:
        endpoints = {call.endpoint for call in self.calls if call.agent == agent}
        assert len(endpoints) == 1, f"{agent} was addressed with {endpoints}"
        return next(iter(endpoints))

    def client(self, deployment: str, endpoint: Any = None) -> MagicMock:
        models = self
        client = MagicMock()

        def as_agent(**kwargs: Any) -> MagicMock:
            name = str(kwargs.get("name", ""))
            agent = MagicMock()

            async def run(prompt: str, **_options: Any) -> MagicMock:
                models.calls.append(ModelCall(name, deployment, endpoint, str(prompt)))
                if name in models.before_answer:
                    models.before_answer[name]()
                if name in models.raises:
                    raise models.raises[name]
                response = MagicMock()
                response.value = models.answers[name]
                return response

            agent.run = AsyncMock(side_effect=run)
            return agent

        client.as_agent = as_agent
        return client


def fake_models(**overrides: Any) -> FakeModels:
    from clo.models.agents import ExperimentPlan, FailureAnalysis, ProposerResult, SuccessAnalysis

    answers: dict[str, Any] = {
        PLANNER: ExperimentPlan(
            hypothesis=HYPOTHESIS,
            target_surfaces=["surfaces"],
            change_strategy="Raise the sampler steps",
            expected_impact="A cleaner image",
        ),
        PROPOSER: ProposerResult(rationale="Edited the sampler surface."),
        SUCCESS: SuccessAnalysis(lesson=LESSON, success_summary=SUCCESS_SUMMARY),
        FAILURE: FailureAnalysis(
            diagnosis=DIAGNOSIS, repair_target="revise", revise_direction="Try a smaller graph."
        ),
    }
    answers.update(overrides)
    return FakeModels(answers)


def use_models(monkeypatch: pytest.MonkeyPatch, models: FakeModels) -> FakeModels:
    """Mock the roles' client, and answer the visual analyst from a fake endpoint that scores
    every axis 0.0, so the committed metrics read the same as before the analyst existed."""
    from tests.support.analyst_endpoint import FakeAnalystEndpoint, use_analyst

    monkeypatch.setattr("clo.role_runner.get_openai_client", models.client)
    use_analyst(monkeypatch, FakeAnalystEndpoint(score=0.0))
    return models


def use_comfyui(monkeypatch: pytest.MonkeyPatch, source: Any) -> ModelConnector:
    import comfy_opt.adapter

    connector = ModelConnector(source)
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", connector)
    return connector


class SourceThatFailsFrom(FakeRunSource):
    """A scripted ComfyUI whose `call` fails from its `nth` use on (1-based), raising what
    `make_error` builds. Optimus deep-copies the adapter and so the fake it reaches, which an
    exception instance carrying extra constructor arguments does not survive; hence a factory."""

    def __init__(
        self, call: str, nth: int, make_error: Callable[[], Exception], **kwargs: Any
    ) -> None:
        super().__init__(**kwargs)
        self._call_name, self._nth, self._make_error = call, nth, make_error

    def _enter(self, call: str) -> None:
        self.calls.append(call)
        if call == self._call_name and self.calls.count(call) >= self._nth:
            raise self._make_error()
        fault = self.faults.get(call)
        if fault is not None:
            raise fault


def edit_the_worktree_surface(target: Path, steps: int) -> Callable[[], None]:
    """What the proposer does: set the sampler's steps in the iteration's worktree, the one
    directory under `.clo-worktrees` while the iteration runs."""

    def edit() -> None:
        [worktree] = [p for p in (target / ".clo-worktrees").iterdir() if p.is_dir()]
        path = worktree / "surfaces" / "sampler.yaml"
        document = yaml.safe_load(path.read_text())
        document["3"]["steps"] = steps
        path.write_text(yaml.safe_dump(document, sort_keys=False))

    return edit


def optimize(target: Path, run_id: str = "r1") -> Any:
    from clo.cli.app import app as clo_app

    return CliRunner().invoke(
        clo_app, ["optimize", "-d", str(target), "-o", "json", "--run-id", run_id]
    )


def experiment_branch(run_id: str = "r1") -> str:
    from clo.core.git_ops import experiment_branch_name

    return str(experiment_branch_name(run_id))


def subjects(target: Path, branch: str) -> list[str]:
    return git(target, "log", "--format=%s", branch).splitlines()


def current_branch(target: Path) -> str:
    return git(target, "rev-parse", "--abbrev-ref", "HEAD")


def output_dir(target: Path, name: str, run_id: str = "r1") -> Path:
    """Where optimus has the adapter write: `<target>/clo/output/<chain run id>/<name>`."""
    return target / "clo" / "output" / run_id / name


def head_message(target: Path, branch: str) -> str:
    return git(target, "show", "--no-patch", "--format=%B", git(target, "rev-parse", branch))
