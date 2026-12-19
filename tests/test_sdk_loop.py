"""The adapter inside the installed optimus loop, with a scripted SDK conversation.

Every test drives the real `clo optimize` command, the real loader, local Git and the Claude Agent
SDK's bundled CLI against a loopback stub, with a scripted ComfyUI and analyst in place of the
live ones. The conversation's file tools make the edits. These tests prove what the adapter adds
to a run: its Check feedback, its runner failures, its evaluation and what a reader recovers from
the recorded ancestry. Framework-only branches (turn failures, abandonment arithmetic, interrupts,
resume) are proved upstream by optimus's own scripted suite and are not repeated here.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from clo.cli.app import app as clo_app
from typer.testing import CliRunner, Result

from comfy_opt.comfy_client import ComfyUnreachableError, OutputRef
from tests.support.analyst_endpoint import ANALYST_KEY
from tests.support.attempts import advertised, drifted
from tests.support.models import SD15
from tests.support.scripted_sdk import Files, Step, scripted_run
from tests.support.sdk_project import (
    REFERENCE_BYTES,
    RENDERED,
    SEED,
    Judgment,
    ScriptedComfy,
    build_project,
    clone,
    manifest_of,
    rendering,
)
from tests.support.targets import git

RUN = "sdk-run"
KEEP_ENV = "COMFY_OPT_KEEP_SDK_PROJECT"
"""When set to a directory, the successful run's project and clone are copied there."""

runner = CliRunner()


def optimize(project: Path, run_id: str = RUN) -> Result:
    return runner.invoke(
        clo_app, ["optimize", "-d", str(project), "-o", "json", "--run-id", run_id]
    )


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def edited(
    rel: str, mutate: Callable[[dict[str, Any]], None], *, from_parent: bool = False
) -> Step:
    """A step writing `rel` after `mutate`, from the file as the worktree holds it (or as its
    starting commit holds it), YAML or JSON by suffix."""

    def step(worktree: Path) -> dict[str, str]:
        raw = git(worktree, "show", f"HEAD:{rel}") if from_parent else (worktree / rel).read_text()
        document = (json.loads if rel.endswith(".json") else yaml.safe_load)(raw)
        mutate(document)
        text = (
            json.dumps(document, indent=2) + "\n"
            if rel.endswith(".json")
            else yaml.safe_dump(document, sort_keys=False)
        )
        return {rel: text}

    return step


def restored(*rels: str) -> Step:
    """The named files exactly as the worktree's starting commit holds them."""
    return lambda worktree: {rel: git(worktree, "show", f"HEAD:{rel}") + "\n" for rel in rels}


def together(*steps: Step) -> Step:
    """One proposal writing the files of every step."""
    return lambda worktree: {k: v for step in steps for k, v in step(worktree).items()}


RECORDED = "clo/experiments/sdk-run"


def sdk_steps(started: dict[str, str]) -> dict[str, list[Step]]:
    """exp-001 breaks a frozen input through the template, is corrected, then names a model
    ComfyUI lacks and is repaired. exp-002 and exp-003 each make one edit from the parent they
    were given; `started` records the sampler surface each began with."""
    # The surface entry goes and the template's own value becomes the effective one.
    through_template = together(
        edited("template.json", lambda t: t["3"]["inputs"].update(steps=25)),
        edited("surfaces/sampler.yaml", lambda d: d["3"].pop("steps")),
    )
    corrected_but_broken = together(
        restored("template.json"),
        edited("surfaces/sampler.yaml", lambda d: d["3"].update(cfg=7), from_parent=True),
        edited("surfaces/model.yaml", lambda d: d["4"].update(ckpt_name="gone.ckpt")),
    )
    repaired = edited(
        "surfaces/model.yaml", lambda d: d["4"].update(ckpt_name=SD15), from_parent=True
    )

    def begun(name: str, step: Step) -> Step:
        def record(worktree: Path) -> Files:
            started[name] = (worktree / "surfaces/sampler.yaml").read_text()
            return step(worktree)

        return record

    return {
        "exp-001": [begun("exp-001", through_template), corrected_but_broken, repaired],
        "exp-002": [
            begun("exp-002", edited("surfaces/sampler.yaml", lambda d: d["3"].update(cfg=6)))
        ],
        "exp-003": [
            begun(
                "exp-003",
                edited(
                    "surfaces/prompts.yaml",
                    lambda d: d["6"].update(text="a glass bottle at golden hour"),
                ),
            )
        ],
    }


def changed_lines(repo: Path, parent: str, commit: str) -> dict[str, list[str]]:
    """The exact added and removed lines of each workflow file between two recorded commits."""
    patch = git(repo, "diff", "--unified=0", parent, commit, "--", "template.json", "surfaces")
    found: dict[str, list[str]] = {}
    current = ""
    for line in patch.splitlines():
        if line.startswith("diff --git"):
            current = line.split(" b/")[1]
            found[current] = []
        elif line[:1] in "+-" and not line.startswith(("+++", "---")):
            found[current].append(line)
    return found


def test_a_measured_run_recovers_its_ancestry_and_evidence_from_a_fresh_clone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = build_project(
        tmp_path,
        monkeypatch,
        [
            Judgment(0.0),  # the baseline: a usable zero
            Judgment(0.4),  # exp-001
            Judgment(0.9, watermark=True),  # exp-002: measured, better, and not eligible
            Judgment(0.6),  # exp-003
        ],
    )
    root = project.path
    started: dict[str, str] = {}

    with scripted_run(monkeypatch, root, sdk_steps(started)) as scripted:
        result = optimize(root)

    assert result.exit_code == 0, result.stderr
    scripted.assert_clean()
    model = scripted.model
    outcome = json.loads(result.stdout)
    assert (outcome["status"], outcome["completion_reason"], outcome["halt"]) == (
        "completed",
        "budget_exhausted",
        None,
    )

    # A rejected frozen input is answered in the same conversation, safely and with no render.
    assert model.turns_of("exp-001") == ["opening", "check", "repair", "evaluation"]
    assert model.turns_of("exp-002") == model.turns_of("exp-003") == ["opening", "evaluation"]
    [objection] = model.text_of("exp-001", "check")
    assert "Input steps of node 3 is frozen" in objection
    assert "25" not in objection and "20" not in objection
    [repair] = model.text_of("exp-001", "repair")
    assert "phase: submit" in repair and "code: comfy_rejected" in repair
    assert "gone.ckpt" not in repair
    attempts = sorted(p.name for p in (root / "clo/output/sdk-run/exp-001").iterdir())
    assert attempts == ["attempt-001", "attempt-002"]  # the Check round consumed no attempt
    assert [len(project.comfy.submitted), project.comfy.calls.count("submit")] == [4, 5]

    # Every render carried the pinned seed and the frozen steps; the bound image was uploaded
    # from the project's own bytes each time; only the three measured attempts were judged.
    for graph in project.comfy.submitted:
        assert graph["3"]["inputs"]["seed"] == SEED and graph["3"]["inputs"]["steps"] == 20
    assert project.comfy.uploaded == [REFERENCE_BYTES] * 5  # the rejected attempt uploaded too
    assert len(project.analyst.requests) == 4
    assert started["exp-002"] == started["exp-003"] != started["exp-001"]  # from exp-001's tree
    assert "cfg: 7" in started["exp-003"] and "cfg: 6" not in started["exp-003"]

    # A reader holding only a fresh clone recovers each parent and exact workflow diff.
    fresh = clone(root, tmp_path / "reader")
    assert not (fresh / "clo/output").exists()
    from clo.core.experiment_history import derive_baseline
    from clo.core.git_ops import get_experiment_log, get_raw_experiment_commits

    baseline = derive_baseline(get_raw_experiment_commits(RECORDED, cwd=fresh))
    assert baseline is not None and baseline.primary_score == 0.0 and baseline.eligible
    records = {r.experiment_id: r for r in get_experiment_log(RECORDED, cwd=fresh)}
    one, two, three = records["exp-001"], records["exp-002"], records["exp-003"]
    assert [r.outcome for r in (one, two, three)] == ["measured"] * 3
    assert one.measured_parent == baseline.commit_sha
    assert two.measured_parent == three.measured_parent == one.commit_sha  # not exp-002's
    assert (one.eligible, two.eligible, three.eligible) == (True, False, True)
    assert two.constraints["forbidden.watermark"] == "failed"
    assert (one.check_retries, one.repairs) == (1, 1)
    assert three.metrics_before == one.metrics_after  # two scores and the blend, from the parent
    assert three.metrics_before["adherence"] == three.metrics_before["weighted_blend"] == 0.4
    assert (three.metrics_after["adherence"], three.metrics_after["weighted_blend"]) == (0.6, 0.6)
    assert (one.primary_before, one.primary_after) == (0.0, 0.4)
    assert changed_lines(fresh, baseline.commit_sha, one.commit_sha) == {
        "surfaces/sampler.yaml": ["-  cfg: 8", "+  cfg: 7"]
    }
    assert changed_lines(fresh, one.commit_sha, two.commit_sha) == {
        "surfaces/sampler.yaml": ["-  cfg: 7", "+  cfg: 6"]
    }
    assert changed_lines(fresh, three.measured_parent or "", three.commit_sha) == {
        "surfaces/prompts.yaml": [
            "-  text: beautiful scenery nature glass bottle landscape",
            "+  text: a glass bottle at golden hour",
        ]
    }

    # The record names the exact attempt that earned its score, so its manifest and image bytes
    # resolve in the original project even though every attempt rendered the same file name.
    digests = []
    for index, record in enumerate((one, two, three), start=1):
        attempt = record.output_subpath
        assert attempt.startswith(f"sdk-run/{record.experiment_id}/")
        assert record.evidence_ref == f"clo/output/{attempt}"
        manifest = manifest_of(root, record.evidence_ref)
        [replica] = manifest["replicas"]
        [output] = replica["outputs"]
        retained = (root / record.evidence_ref / output["file"]).read_bytes()
        assert output["file"].endswith(RENDERED)
        assert output["sha256"] == sha256(retained) == sha256(rendering(index))
        assert replica["seeds"] == {"3.seed": SEED}
        assert manifest["references"][0]["sha256"] == sha256(REFERENCE_BYTES)
        digests.append(output["sha256"])
    assert one.output_subpath.endswith("attempt-002")  # attempt-001 is the rejected submission
    assert len(set(digests)) == 3
    failed = json.loads((root / "clo/output/sdk-run/exp-001/attempt-001/status.json").read_text())
    assert failed["state"] == "failed" and failed["failure"]["code"] == "comfy_rejected"
    assert "gone.ckpt" in failed["failure"]["message"]  # retained locally, never released
    assert not (root / "clo/output/sdk-run/exp-001/attempt-001/manifest.json").exists()

    # The optimizer's key, the analyst's key and the analyst's words never reach the conversation.
    sent = scripted.gateway.everything_sent()
    for secret in (ANALYST_KEY, "THE-ANALYST"):
        assert secret not in sent + result.stdout + result.stderr
    kept = os.environ.get(KEEP_ENV)
    if kept:
        shutil.copytree(root, Path(kept) / "project", symlinks=True)
        shutil.copytree(fresh, Path(kept) / "clone", symlinks=True)


def baseline_attempts(project: Path, run_id: str = RUN) -> list[Path]:
    """The attempt leaves a baseline left under the project's retained output, in order."""
    return sorted((project / "clo" / "output" / run_id / "baseline").glob("attempt-*"))


def image_of(leaf: Path) -> bytes:
    """The one image an attempt retained."""
    (image,) = leaf.glob(f"outputs/*/*/{RENDERED}")
    return image.read_bytes()


def test_an_unjudged_baseline_aborts_at_exit_zero_and_a_completed_run_is_told_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = build_project(tmp_path, monkeypatch, [Judgment(0.5)], analyst=False)

    with scripted_run(monkeypatch, project.path, {}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 0, result.stderr
    outcome = json.loads(result.stdout)
    assert (outcome["status"], outcome["completion_reason"]) == ("aborted", "baseline_unusable")
    assert outcome["halt"] is None and outcome["total_experiments"] == 0
    assert scripted.gateway.requests == []  # no conversation was opened
    assert git(project.path, "branch", "--list", RECORDED) == ""
    (leaf,) = baseline_attempts(project.path)
    assert image_of(leaf) == rendering(0)  # the unmeasured image is retained
    # The execution settled before any measurement, so the unscored attempt is terminal and
    # verifiable: its status is final and every digest the engine recorded still holds.
    assert json.loads((leaf / "status.json").read_text())["state"] == "complete"
    assert advertised(project.path) and drifted(project.path) == {}
    scripted.assert_clean()

    with scripted_run(monkeypatch, project.path, {}) as repeat_scripted:
        repeated = optimize(project.path)  # the same run id: only a new one can measure again

    assert repeated.exit_code != 0
    assert json.loads(repeated.stderr.strip().splitlines()[-1])["code"] == "OUTPUT_CLAIMED"
    assert len(project.comfy.submitted) == 1  # the refused repeat rendered nothing
    assert baseline_attempts(project.path) == [leaf]
    assert image_of(leaf) == rendering(0)
    repeat_scripted.assert_clean()


def test_unavailable_scoring_halts_the_run_without_a_record_or_the_analysts_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = build_project(
        tmp_path, monkeypatch, [Judgment(0.5)], analyst_replies=["http_500"] * 60
    )

    with scripted_run(monkeypatch, project.path, {}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 2
    error = json.loads(result.stderr.strip().splitlines()[-1])
    assert error["code"] == "infrastructure_halt"
    assert "analyst could not judge" in error["message"]
    assert "server error" not in result.stderr
    assert git(project.path, "branch", "--list", RECORDED) == ""
    assert scripted.gateway.requests == []
    scripted.assert_clean()


def test_an_unreachable_server_at_the_probe_halts_without_a_repair_turn_or_a_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    comfy = ScriptedComfy(fault_at={"check_reachable": (2, ComfyUnreachableError("refused"))})
    project = build_project(tmp_path, monkeypatch, [Judgment(0.3)], comfy=comfy)
    steps = sdk_steps({})

    with scripted_run(monkeypatch, project.path, {"exp-001": [steps["exp-001"][1]]}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 2
    error = json.loads(result.stderr.strip().splitlines()[-1])
    assert error["code"] == "infrastructure_halt"
    assert "unreachable" in error["message"]
    assert "refused" not in result.stderr
    assert scripted.model.turns_of("exp-001") == ["opening"]  # not told to repair the workflow
    recorded = git(project.path, "log", "--format=%s", RECORDED)
    assert "exp-001" not in recorded and "baseline" in recorded
    scripted.assert_clean()


def test_a_server_lost_after_the_probe_halts_without_a_repair_or_a_charge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unavailable environment is not a workflow fault: a server lost between the probe and
    the submission halts as infrastructure, with no repair turn, no charge and no record."""
    comfy = ScriptedComfy(fault_at={"submit": (2, ComfyUnreachableError("refused"))})
    project = build_project(
        tmp_path, monkeypatch, [Judgment(0.0), Judgment(0.3)], comfy=comfy, max_iterations=1
    )
    cfg = edited("surfaces/sampler.yaml", lambda d: d["3"].update(cfg=7))
    prompt = edited("surfaces/prompts.yaml", lambda d: d["6"].update(text="a glass bottle"))

    with scripted_run(monkeypatch, project.path, {"exp-001": [cfg, prompt]}) as scripted:
        result = optimize(project.path)

    assert result.exit_code == 2
    error = json.loads(result.stderr.strip().splitlines()[-1])
    assert error["code"] == "infrastructure_halt"
    # A connection lost at the enqueue is an unanswered submission, whatever the server did with
    # it, so the engine words the halt: nothing is resubmitted and the candidate is not blamed.
    assert "did not acknowledge a submission" in error["message"]
    assert "refused" not in result.stderr
    assert scripted.model.turns_of("exp-001") == ["opening"]  # not told to repair the workflow
    recorded = git(project.path, "log", "--format=%s", RECORDED)
    assert "exp-001" not in recorded and "baseline" in recorded
    scripted.assert_clean()


def test_a_baseline_lost_to_scoring_keeps_its_image_and_an_explicit_retry_adds_an_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = build_project(
        tmp_path,
        monkeypatch,
        [Judgment(0.5), Judgment(0.6)],  # the retried baseline, then its one experiment
        analyst_replies=["http_500"] * 60,
        max_iterations=1,
    )
    # The retry continues into the loop, so the conversation needs one precise turn to take.
    one_edit = {"exp-001": [edited("surfaces/sampler.yaml", lambda d: d["3"].update(cfg=7))]}

    with scripted_run(monkeypatch, project.path, one_edit) as scripted:
        halted = optimize(project.path)
        (first,) = baseline_attempts(project.path)
        retained = image_of(first)
        baseline_renders = len(project.comfy.submitted)
        project.analyst.replies.clear()  # the operator fixed the cause and repeats the command
        retried = optimize(project.path)

    assert halted.exit_code == 2
    assert retained == rendering(0)
    assert retried.exit_code == 0, retried.stderr
    first_leaf, second_leaf = baseline_attempts(project.path)
    assert first_leaf == first
    assert image_of(first_leaf) == retained  # the first image is untouched
    assert image_of(second_leaf) == rendering(1)  # the retry rendered anew
    # Baseline attempts and experiment renders are counted apart.
    assert baseline_renders == 1
    experiment_renders = len(project.comfy.submitted) - baseline_renders - 1
    assert experiment_renders == 1
    assert len(baseline_attempts(project.path)) == 2
    scripted.assert_clean()


class LateEditComfy(ScriptedComfy):
    """The scripted server, recording each image it fetches and calling `after_fetch` with the
    fetch's index once the image is in place, so a test can act between render and judgment."""

    def __init__(self) -> None:
        super().__init__()
        self.fetched: list[bytes] = []
        self.after_fetch: Callable[[int], None] = lambda _index: None

    def fetch_output(self, ref: OutputRef, dest_dir: Path) -> Path:
        path = super().fetch_output(ref, dest_dir)
        self.fetched.append(path.read_bytes())
        self.after_fetch(len(self.fetched) - 1)
        return path


def drift_after_fetch(root: Path, index: int) -> Callable[[int], None]:
    """Change the measured sampler surface in the experiment's checkout, once, right after the
    `index`-th image arrives: the workflow no longer matches what was rendered."""
    fired: list[int] = []

    def drift(fetched: int) -> None:
        if fetched != index or fired:
            return
        fired.append(fetched)
        (checkout,) = [p for p in (root / ".clo-worktrees").iterdir() if p.is_dir()]
        path = checkout / "surfaces/sampler.yaml"
        document = yaml.safe_load(path.read_text())
        document["3"]["cfg"] = 9
        path.write_text(yaml.safe_dump(document, sort_keys=False))

    return drift


def contents(leaf: Path) -> dict[str, str]:
    """Every file an attempt retained, by relative path, with its digest."""
    files = sorted(p for p in leaf.rglob("*") if p.is_file())
    return {str(p.relative_to(leaf)): sha256(p.read_bytes()) for p in files}


@pytest.mark.parametrize("failure", ["analyst", "drift"])
def test_an_unrecorded_experiment_keeps_its_image_and_an_explicit_retry_adds_an_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    comfy = LateEditComfy()
    project = build_project(
        tmp_path,
        monkeypatch,
        [Judgment(0.0), Judgment(0.4)],  # the baseline, then the retried experiment
        comfy=comfy,
        max_iterations=1,
        # The baseline is judged; every request after it fails.
        analyst_replies=["answer", *["http_500"] * 60] if failure == "analyst" else (),
    )
    root = project.path
    if failure == "drift":
        comfy.after_fetch = drift_after_fetch(root, index=1)
    one_edit = {"exp-001": [edited("surfaces/sampler.yaml", lambda d: d["3"].update(cfg=7))]}
    experiment = root / "clo" / "output" / RUN / "exp-001"

    with scripted_run(monkeypatch, root, one_edit) as scripted:
        halted = optimize(root)

        # The image was rendered and fetched, then the run halted with no measurement.
        assert comfy.fetched == [rendering(0), rendering(1)]
        assert halted.exit_code == 2
        assert "exp-001" not in git(root, "log", "--format=%s", RECORDED)
        assert not [p for p in (root / ".clo-worktrees").iterdir() if p.is_dir()]
        # With the checkout gone, the image and what describes it remain.
        (first,) = sorted(experiment.glob("attempt-*"))
        assert image_of(first) == rendering(1)
        assert {"status.json", "manifest.json"} <= set(contents(first))
        [lost] = manifest_of(root, str(first.relative_to(root)))["replicas"][0]["outputs"]
        assert lost["sha256"] == sha256(rendering(1))
        retained = contents(first)

        project.analyst.replies.clear()  # the operator repeats the command under the same run
        retried = optimize(root)

    assert retried.exit_code == 0, retried.stderr
    first_leaf, second_leaf = sorted(experiment.glob("attempt-*"))
    assert first_leaf == first and contents(first_leaf) == retained  # nothing earlier changed
    assert second_leaf.name != first_leaf.name
    # The run rendered the experiment once more and measured the baseline only once.
    assert comfy.fetched == [rendering(0), rendering(1), rendering(2)]
    assert len(baseline_attempts(root)) == 1

    # The measurement names the attempt that earned it, with its own image and digest.
    from clo.core.git_ops import get_experiment_log

    [record] = [r for r in get_experiment_log(RECORDED, cwd=root) if r.experiment_id == "exp-001"]
    assert record.outcome == "measured"
    assert record.output_subpath == f"{RUN}/exp-001/{second_leaf.name}"
    assert record.evidence_ref == f"clo/output/{record.output_subpath}"
    [output] = manifest_of(root, record.evidence_ref)["replicas"][0]["outputs"]
    assert image_of(second_leaf) == rendering(2)
    assert output["sha256"] == sha256(rendering(2)) != sha256(rendering(1))
    scripted.assert_clean()
