"""The scripted ComfyUI service and the tint target that the directed-execution checks rely on.

These pass against the existing product. They show the harness counts what the server accepted
independently of the caller, and that the tint target is a ready candidate under today's
preparation, so a directed-execution failure points at execution rather than at its fixtures.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from tests.support.execution import (
    SCOPE,
    TINT,
    Driver,
    Interrupted,
    ScriptedComfy,
)

pytestmark = pytest.mark.usefixtures("isolated_git")


def test_the_tint_target_prepares_a_ready_candidate_whose_only_change_is_the_tint(
    tmp_path: Path,
) -> None:
    candidate = Driver(tmp_path).candidate()

    assert candidate.ready
    assert [(c.node_id, c.key, c.before, c.after) for c in candidate.difference.controls] == [
        ("20", "strength", 0.0, 0.15)
    ]
    assert candidate.difference.nodes == () and candidate.difference.links == ()
    assert SCOPE == ("20",) and TINT.node_id == "20"


def test_a_lost_acknowledgement_is_still_an_acceptance_the_server_counts() -> None:
    service = ScriptedComfy(enqueue=("lose_acknowledgement",))

    with pytest.raises(ComfyUnreachableError):
        service.submit({"9": {"class_type": "SaveImage", "inputs": {}}})

    assert service.submissions == 1 and service.enqueue_calls == 1
    assert service.await_completion("server-0001").status == "success"


def test_a_death_before_acceptance_is_a_call_the_server_never_took() -> None:
    service = ScriptedComfy(enqueue=("die_before_accept",))

    with pytest.raises(Interrupted):
        service.submit({})

    assert service.submissions == 0 and service.enqueue_calls == 1


def test_an_unchanged_graph_renders_identical_bytes_and_a_changed_one_does_not() -> None:
    service = ScriptedComfy()
    graph = {"9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "a"}}}
    other = {"9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "b"}}}
    ids = [service.submit(g) for g in (graph, graph, other)]

    rendered = [service.rendered(i) for i in ids]

    assert rendered[0] == rendered[1] != rendered[2]


def test_a_job_the_server_forgot_is_unknown_rather_than_empty() -> None:
    service = ScriptedComfy()
    prompt_id = service.submit({})
    service.forget_jobs()

    with pytest.raises(ComfyOptError) as raised:
        service.run_outputs(prompt_id)

    assert raised.value.code == "comfy_response_unrecognized"
