"""What the platform checks on its own before it submits what a caller approved.

The caller (Optimus) authorizes: grant, scope, targets and input drift are its checks and its
tests. The platform re-derives the execution from the checkout it is handed, so it can promise
that the graph, the image bytes and the seed policy it submits are the approved ones. These cases
call the registered adapter's `run` as the engine does, with a deliberately wrong approval, and
read what it reports and what the scripted service was asked.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from clo.core.plugin_context import PluginContext
from clo.models.domain import DomainContext, ExecutionFacts, InputIdentity, Work
from clo.models.evaluation import ExecutionConfig

from comfy_opt.adapter import ComfyOptPlatformAdapter, Connect
from comfy_opt.core.run_record import ExecutionJournal
from tests.support.detached import detached, plan, write_literal
from tests.support.execution import REFERENCE_BYTES, SCOPE, TINT, Driver
from tests.support.fakes import Connector
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

DIGEST = hashlib.sha256(REFERENCE_BYTES).hexdigest()


def execute(
    driver: Driver, change: Callable[[DomainContext], DomainContext] = lambda c: c
) -> tuple[ExecutionFacts, Path]:
    """Prepare the tint in a detached checkout, approve exactly that, let `change` corrupt the
    approval, and run the registered adapter on it. Returns its report and its output leaf."""
    project = driver.target
    manifest = PluginContext.load_manifest_only(project).manifest
    with detached(project) as checkout:
        assert write_literal(checkout, scope=SCOPE, edits=[TINT]) == ()
        reviewed = plan(checkout, driver.service, project)
        context = DomainContext(
            base_commit=git(project, "rev-parse", "HEAD"),
            candidate_digest="digest",
            inputs=[
                InputIdentity(slot=r.slot, path=r.image, sha256=r.sha256)
                for r in reviewed.staged.references
            ],
            targets=list(reviewed.targets),
            settings=reviewed.settings,
            seed=reviewed.seed,
            facts=reviewed.facts,
            limits=Work(
                submissions=reviewed.submissions,
                replicas=reviewed.replicas,
                outputs=reviewed.outputs,
            ),
        )
        leaf = project / "clo" / "output" / "iteration" / "attempt"
        config = ExecutionConfig(
            policy_path=checkout / "clo" / "policy.yaml",
            trace_dir=checkout / "clo" / "traces",
            project_dir=project,
            run_id="operation",
            experiment_id="iteration",
            attempt_id="attempt",
            experiment_dir=leaf.parent,
            output_dir=leaf,
            env={},
            domain=change(context),
        )
        adapter = ComfyOptPlatformAdapter(cast(Connect, Connector(driver.service)))
        output = adapter.run(checkout, manifest, config)
    assert output.execution is not None
    return output.execution, leaf


def test_the_approved_execution_is_submitted_once_with_one_receipt_per_replica(
    tmp_path: Path,
) -> None:
    driver = Driver(tmp_path)

    facts, leaf = execute(driver)

    assert facts.outcome == "succeeded"
    assert driver.service.enqueue_calls == 1 and driver.service.uploaded == [REFERENCE_BYTES]
    [receipt] = facts.submissions
    assert (receipt.replica, receipt.state) == (0, "accepted")
    assert receipt.reference == driver.service.accepted[0].prompt_id
    journal = ExecutionJournal.model_validate_json((leaf / "execution.json").read_text())
    assert [(r.state, r.completed) for r in journal.receipts] == [("accepted", True)]
    assert journal.evidence is not None  # durable before any assessment


@pytest.mark.parametrize(
    ("what", "corrupt", "named"),
    [
        pytest.param(
            "graph",
            lambda c: c.model_copy(update={"facts": {"graph_sha256": "0" * 64}}),
            "graph",
            id="another_graph",
        ),
        pytest.param(
            "image",
            lambda c: c.model_copy(
                update={"inputs": [i.model_copy(update={"sha256": "1" * 64}) for i in c.inputs]}
            ),
            "subject",
            id="another_image",
        ),
        pytest.param(
            "seed",
            lambda c: c.model_copy(update={"seed": {"3.seed": 7}}),
            "3.seed",
            id="another_seed",
        ),
        pytest.param(
            "settings",
            lambda c: c.model_copy(
                update={"settings": {**c.settings, "3.cfg": 9}}
            ),
            "3.cfg",
            id="another_setting",
        ),
        pytest.param(
            "work",
            lambda c: c.model_copy(update={"limits": Work(submissions=0, replicas=0, outputs=0)}),
            "work",
            id="work_beyond_the_limit",
        ),
    ],
)
def test_an_execution_that_is_not_the_approved_one_uploads_and_submits_nothing(
    tmp_path: Path, what: str, corrupt: Callable[[DomainContext], DomainContext], named: str
) -> None:
    driver = Driver(tmp_path)

    facts, leaf = execute(driver, corrupt)

    assert facts.outcome == "failed" and facts.submissions == []
    assert driver.service.enqueue_calls == 0 and driver.service.uploads == []
    journal = ExecutionJournal.model_validate_json((leaf / "execution.json").read_text())
    assert journal.receipts == ()
    failure: Any = journal.evidence and journal.evidence.failure
    assert failure.code == "approval_refused" and named in failure.message
    assert what  # the case id says which approval was wrong
