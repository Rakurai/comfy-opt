"""A disposable ComfyUI project for the installed optimus loop, and the offline doubles around it.

`build_project` imports the text-to-image fixture and commits the configuration an operator would
write: a goal with two axes, a required and a forbidden element, a pinned seed and a bound
reference image; a policy with a frozen input and a small budget; the analyst's block and the
declaration of its key. `ScriptedComfy` renders the same file name with different bytes on each
submission, and `ScriptedAnalyst` judges each image from a script, so a run's scores and
eligibility are decided by the test, not by pixels.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

import comfy_opt.adapter
import comfy_opt.cli
from comfy_opt.comfy_client import OutputRef
from tests.support.analyst_endpoint import FakeAnalystEndpoint, configure_analyst
from tests.support.checks import add_image_loader, declare_slots, write_bindings, write_goal
from tests.support.models import sd15_installed
from tests.support.offline_comfy import OfflineComfy, OfflineConnector
from tests.support.png import png_bytes
from tests.support.targets import commit_all, git, import_t2i, load_yaml

SEED = 12345
REFERENCE = "input/ref.png"
REFERENCE_BYTES = png_bytes(6, 6, (10, 120, 200))
RENDERED = "ComfyUI_00001_.png"
"""Every submission renders this name; only the bytes differ."""

AXES = ("adherence", "realism")
REQUIRED = "subject"
FORBIDDEN = "watermark"


def rendering(index: int) -> bytes:
    """The bytes the `index`-th accepted submission renders."""
    return png_bytes(8 + index, 4 + index, (30 * index % 255, 40, 200 - index))


class ScriptedComfy(OfflineComfy):
    """The offline server rendering distinct bytes under one file name on each submission."""

    def __init__(self, **script: Any) -> None:
        super().__init__(sd15_installed(), **script)
        self.uploaded: list[bytes] = []

    def upload_reference(self, source: Path, name: str) -> str:
        self.uploaded.append(source.read_bytes())
        return super().upload_reference(source, name)

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        path = super().fetch_output(ref, dest_dir)
        path.write_bytes(rendering(len(self.submitted) - 1))
        return path


@dataclass
class Judgment:
    """What the analyst answers for one image: a score for every axis, and the forbidden element
    detected or not."""

    score: float
    watermark: bool = False


@dataclass
class ScriptedAnalyst(FakeAnalystEndpoint):
    """Judges the n-th image from `script`; past its end the last judgment repeats."""

    script: Sequence[Judgment] = field(default_factory=lambda: [Judgment(0.5)])

    def answer(self, body: dict[str, Any]) -> dict[str, Any]:
        judgment = self.script[min(len(self.requests) - 1, len(self.script) - 1)]
        self.scores = dict.fromkeys(AXES, judgment.score)
        watermark = "present" if judgment.watermark else "absent"
        self.detections = {REQUIRED: "present", FORBIDDEN: watermark}
        return super().answer(body)


@dataclass
class Project:
    path: Path
    comfy: ScriptedComfy
    analyst: ScriptedAnalyst


def build_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    judgments: Sequence[Judgment],
    *,
    analyst: bool = True,
    max_iterations: int = 3,
    comfy: ScriptedComfy | None = None,
    analyst_replies: Sequence[Any] = (),
) -> Project:
    """Import the fixture and commit its configuration as the run's starting point."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    (tmp_path / "gitconfig").write_text(
        "[user]\n\tname = test\n\temail = test@localhost\n[commit]\n\tgpgsign = false\n"
    )
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    comfy = comfy or ScriptedComfy()
    connector = OfflineConnector(comfy)
    monkeypatch.setattr(comfy_opt.cli, "_connect_comfy", connector)
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", connector)

    target, _ = import_t2i(tmp_path)
    add_image_loader(target, "10")
    declare_slots(target, ("reference", "10"))
    (target / "input").mkdir(exist_ok=True)
    (target / REFERENCE).write_bytes(REFERENCE_BYTES)
    write_bindings(target, ("reference", REFERENCE, "the subject to match"))
    write_goal(
        target,
        axes=[{"name": n, "description": f"What {n} means", "weight": 1} for n in AXES],
        required_elements=[REQUIRED],
        forbidden_elements=[FORBIDDEN],
        pinned_inputs=[{"node_id": "3", "key": "seed", "value": SEED}],
        input_slots=[{"name": "reference", "node_id": "10"}],
    )
    policy_path = target / "clo" / "policy.yaml"
    policy = load_yaml(policy_path)
    policy["platform_policy"]["tuning"]["frozen"] = [{"node_id": "3", "key": "steps"}]
    policy["stop_conditions"] = {"max_iterations": max_iterations}
    policy_path.write_text(_yaml(policy))
    scripted = ScriptedAnalyst(script=list(judgments), replies=list(analyst_replies))
    if analyst:
        configure_analyst(target, monkeypatch, scripted)
    commit_all(target)
    return Project(target, comfy, scripted)


def _yaml(document: dict[str, Any]) -> str:
    import yaml

    return yaml.safe_dump(document, sort_keys=False)


def clone(project: Path, destination: Path) -> Path:
    """A fresh clone of the project: committed files and branches only, no media."""
    subprocess.run(
        ["git", "clone", "--quiet", "--no-local", str(project), str(destination)],
        check=True,
        capture_output=True,
    )
    remote = git(destination, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/")
    for ref in remote.splitlines():
        name = ref.removeprefix("origin/")
        if name not in {"HEAD", "main", "master"}:
            git(destination, "branch", name, ref)
    return destination


def show(repo: Path, revision: str, path: str) -> str:
    return git(repo, "show", f"{revision}:{path}")


def manifest_of(project: Path, evidence_ref: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((project / evidence_ref / "manifest.json").read_text())
    return document
