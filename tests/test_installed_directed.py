"""One authorized literal change, reviewed and executed by the installed engine and platform.

The engine is Optimus's own `review` and `run`. The platform is whatever the `clo.platforms` entry
point loads for this project's manifest, so the test fails until the registered adapter itself
offers directed work: no stand-in class is passed to the engine. ComfyUI is the scripted service of
`tests.support.execution`, which counts what it accepted independently of any record. The grant is
Optimus's own `Grant`, written here from the reviewed values the way an operator would, never by
the platform.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from clo.adapters.base import PlatformAdapter
from clo.adapters.registry import load_adapter
from clo.core.directed import review, run
from clo.models.directed import Budget, DirectedReview, Grant, Resources
from clo.models.domain import Work
from clo.models.manifest import Manifest

import comfy_opt.adapter
from tests.support.checks import write_workflow_inputs
from tests.support.execution import ScriptedComfy, tint_target
from tests.support.fakes import Connector
from tests.support.proposals import commit_parent
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")


TINT: dict[str, object] = {"edits": [{"node_id": "20", "key": "strength", "value": 0.15}]}


def load(manifest: Manifest) -> PlatformAdapter:
    return load_adapter(manifest)


def granted(reviewed: DirectedReview) -> Grant:
    """What an operator who read this review would allow: that candidate and nothing wider."""
    work = reviewed.expected_work
    return Grant(
        candidate_digest=reviewed.candidate_digest,
        base_commit=reviewed.base.commit,
        expected_head=reviewed.project_head,
        allowed_paths=reviewed.scope.allowed_paths,
        targets=reviewed.targets,
        inputs={item.slot: item.sha256 for item in reviewed.inputs},
        resources=Resources(replicas=work.replicas, outputs=work.outputs),
        budget=Budget(submissions=work.submissions),
    )


def test_the_registered_platform_reviews_and_executes_one_authorized_literal_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tint_target(tmp_path)
    write_workflow_inputs(project, pins=[("3", "seed", 42)])
    commit_parent(project)
    service = ScriptedComfy()
    monkeypatch.setattr(comfy_opt.adapter, "connect_comfy", Connector(service))
    head = git(project, "rev-parse", "HEAD")

    reviewed = review(project, head, TINT, load)

    assert reviewed.blockers == []
    assert reviewed.targets == ["20.strength"]
    assert [(f.path, f.change) for f in reviewed.difference.files] == [
        ("surfaces/misc.yaml", "modified")
    ]
    assert "-  strength: 0.0\n+  strength: 0.15\n" in reviewed.difference.diff
    assert reviewed.seed == {"3.seed": 42}
    assert reviewed.expected_work == Work(submissions=1, replicas=1, outputs=1)
    assert service.enqueue_calls == 0  # reviewing submits nothing

    ran = run(
        project,
        reviewed.model_dump(mode="json"),
        granted(reviewed).model_dump(mode="json"),
        "tint-once",
        load,
    )

    assert service.enqueue_calls == 1 and service.submissions == 1
    [job] = service.accepted
    assert job.graph["20"]["inputs"]["strength"] == 0.15
    assert job.graph["3"]["inputs"]["seed"] == 42
    assert ran.operation_id == "tint-once" and ran.outcome == "succeeded"
    [attempt] = ran.attempts
    assert [(s.state, s.reference) for s in attempt.submissions] == [("accepted", job.prompt_id)]
    [slot] = attempt.outputs
    assert slot.file is not None
    assert (project / slot.file).read_bytes() == service.rendered(job.prompt_id)
    assert {f.status for f in attempt.files} == {"verified"}
    assert git(project, "diff", "HEAD") == ""  # the project's own files are as they were
