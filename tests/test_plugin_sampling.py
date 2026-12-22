"""R1 to R3, R5, R6 of slice 229: execute renders the samples a request names, with seeds that
follow the PRD's derivation (X2 to X4), against the scripted fake facade.

The tests state the derivation's properties (sample 1 unchanged, later samples change only seed
inputs, values in `0 .. 2**64 - 1`, a function of the stored value and the sample index alone,
distinct across indices) and never its formula. The fixture workflow stores seed
156680208700286 in input `seed` of node 3, so a realized input is named `3.seed`. Behavior is
that of the specification section "Sampling settled in slice 229".
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from clo.models.plugin import ExecutionResult

from comfy_opt.comfy_client import ExecutionError, RunOutcome
from comfy_opt.core.errors import ComfyOptError
from tests.support.catalogs import catalog, node_spec, widget
from tests.support.plugin import (
    edit_workflow,
    execution_request,
    installed_catalog,
    make_plugin,
    workflow_project,
)
from tests.support.png import png_bytes
from tests.support.run_source import FakeRunSource

STORED_SEED = 156680208700286
SEED = "3.seed"
UINT64_MAX = 2**64 - 1
LOADER = {"class_type": "LoadImage", "inputs": {"image": "input/photo.png"}}


def render(
    tmp_path: Path,
    *,
    first: int = 1,
    count: int = 1,
    name: str = "evidence",
    project: Path | None = None,
    source: FakeRunSource | None = None,
) -> tuple[ExecutionResult, FakeRunSource, Path]:
    """Execute one request; returns the result, the fake it ran against and the evidence dir."""
    project = project or workflow_project(tmp_path)
    source = source or FakeRunSource()
    evidence_dir = tmp_path / name
    request = execution_request(project, evidence_dir, first_sample_index=first, count=count)
    return make_plugin(source).execute(request), source, evidence_dir


def realized_seeds(result: ExecutionResult) -> list[int]:
    seeds = [sample.realized_inputs[SEED] for sample in result.samples]
    assert all(isinstance(seed, int) and not isinstance(seed, bool) for seed in seeds)
    return [int(seed) for seed in seeds]  # type: ignore[arg-type]


def status(evidence_dir: Path) -> dict[str, Any]:
    document = json.loads((evidence_dir / "status.json").read_text())
    assert isinstance(document, dict)
    return document


def realized_seed_of(graph: dict[str, Any]) -> Any:
    return graph["3"]["inputs"]["seed"]


def without_seed(graph: dict[str, Any]) -> dict[str, Any]:
    stripped = copy.deepcopy(graph)
    stripped["3"]["inputs"].pop("seed")
    return stripped


# R1: the count and the realized samples


def test_a_request_for_three_samples_renders_three_with_their_identities(tmp_path: Path) -> None:
    result, source, evidence_dir = render(tmp_path, count=3)

    assert [(s.sample_id, s.index) for s in result.samples] == [
        ("sample-1", 1),
        ("sample-2", 2),
        ("sample-3", 3),
    ]
    assert len(source.submitted) == 3
    assert [o.output_id for o in result.outputs] == ["sample-1/9-0", "sample-2/9-0", "sample-3/9-0"]
    assert [o.sample_id for o in result.outputs] == ["sample-1", "sample-2", "sample-3"]
    assert result.sampling_limitation is None
    assert result.failures == []
    for output in result.outputs:
        assert (evidence_dir / output.evidence.path).is_file()
        assert output.evidence.path.startswith(f"outputs/{output.sample_id}/9-0/")


def test_a_request_for_one_sample_renders_one_image_with_no_limitation(tmp_path: Path) -> None:
    result, source, _ = render(tmp_path, count=1)

    assert len(result.samples) == len(result.outputs) == len(source.submitted) == 1
    assert result.sampling_limitation is None


def test_each_sample_reports_the_seed_it_submitted(tmp_path: Path) -> None:
    result, source, _ = render(tmp_path, count=3)

    submitted = [graph["3"]["inputs"]["seed"] for graph in source.submitted]
    assert realized_seeds(result) == submitted
    assert all(set(s.realized_inputs) == {SEED} for s in result.samples)


# R2: the derivation


def test_sample_one_submits_the_stored_seed_and_only_seed_inputs_differ_afterwards(
    tmp_path: Path,
) -> None:
    project = workflow_project(tmp_path)
    edit_workflow(project, lambda w: w["6"]["inputs"].update(text="a red fox"))
    written = json.loads((project / "workflow.json").read_text())

    _, source, _ = render(tmp_path, project=project, count=4)

    assert len(source.submitted) == 4
    assert source.submitted[0] == written
    assert realized_seed_of(source.submitted[0]) == STORED_SEED
    for graph in source.submitted[1:]:
        assert without_seed(graph) == without_seed(written)


def test_later_seeds_are_unsigned_64_bit_integers_distinct_from_one_another(
    tmp_path: Path,
) -> None:
    result, _, _ = render(tmp_path, count=6)

    seeds = realized_seeds(result)
    assert all(0 <= seed <= UINT64_MAX for seed in seeds)
    assert len(set(seeds)) == 6


def test_a_repeated_request_and_a_prompt_only_edit_render_the_same_seeds(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    first, _, _ = render(tmp_path, project=project, count=4, name="a")
    again, _, _ = render(tmp_path, project=project, count=4, name="b")
    edit_workflow(project, lambda w: w["6"]["inputs"].update(text="a red fox"))
    edited, _, _ = render(tmp_path, project=project, count=4, name="c")

    assert realized_seeds(again) == realized_seeds(first)
    assert realized_seeds(edited) == realized_seeds(first)


def test_other_inputs_never_enter_the_derivation(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    before, _, _ = render(tmp_path, project=project, count=3, name="a")

    def retune(workflow: dict[str, Any]) -> None:
        workflow["3"]["inputs"].update(steps=35, cfg=3.5)
        workflow["5"]["inputs"].update(width=768)

    edit_workflow(project, retune)
    after, _, _ = render(tmp_path, project=project, count=3, name="b")

    assert realized_seeds(after) == realized_seeds(before)


def test_editing_the_seed_input_changes_every_sample_seed(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    before, _, _ = render(tmp_path, project=project, count=3, name="a")
    edit_workflow(project, lambda w: w["3"]["inputs"].update(seed=42))
    after, source, _ = render(tmp_path, project=project, count=3, name="b")

    assert realized_seeds(after)[0] == 42
    assert source.submitted[0]["3"]["inputs"]["seed"] == 42
    pairs = zip(realized_seeds(after), realized_seeds(before), strict=True)
    assert all(new != old for new, old in pairs)


def test_a_catalog_marked_seed_input_is_realized_under_its_own_name(tmp_path: Path) -> None:
    custom = node_spec("CustomSampler", widget("rng", control_after_generate=True), widget("n"))
    project = workflow_project(tmp_path)
    edit_workflow(
        project,
        lambda w: (
            w["3"]["inputs"].pop("seed"),
            w.update({"20": {"class_type": "CustomSampler", "inputs": {"rng": 11, "n": 3}}}),
        ),
    )
    source = FakeRunSource(catalog=catalog(*installed_catalog().nodes.values(), custom))

    result, _, _ = render(tmp_path, project=project, count=2, source=source)

    assert [set(s.realized_inputs) for s in result.samples] == [{"20.rng"}, {"20.rng"}]
    assert result.samples[0].realized_inputs["20.rng"] == 11
    assert result.samples[1].realized_inputs["20.rng"] != 11
    assert result.sampling_limitation is None


def test_seed_inputs_are_found_by_name_when_the_node_catalog_cannot_be_read(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(faults={"node_catalog": ComfyOptError("comfy_failed", "catalog down")})

    result, _, _ = render(tmp_path, count=2, source=source)

    assert [set(s.realized_inputs) for s in result.samples] == [{SEED}, {SEED}]
    assert result.failures == []


# R1: a workflow with no seed input


@pytest.mark.parametrize("count", [1, 4])
def test_a_workflow_with_no_seed_input_renders_once_and_says_why(
    tmp_path: Path, count: int
) -> None:
    project = workflow_project(tmp_path)
    edit_workflow(project, lambda w: w["3"]["inputs"].pop("seed"))

    result, source, _ = render(tmp_path, project=project, count=count)

    assert result.sampling_limitation == "single_realization"
    assert [(s.sample_id, s.realized_inputs) for s in result.samples] == [("sample-1", {})]
    assert len(source.submitted) == len(result.outputs) == 1


def test_a_seed_wired_from_another_node_is_not_a_seed_input(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    edit_workflow(project, lambda w: w["3"]["inputs"].update(seed=["5", 0]))

    result, source, _ = render(tmp_path, project=project, count=3)

    assert result.sampling_limitation == "single_realization"
    assert len(source.submitted) == 1


# R3: continuing the sequence


def test_two_more_samples_continue_the_sequence_with_distinct_seeds(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    first, _, first_dir = render(tmp_path, project=project, count=4, name="first")
    snapshot = {
        path: path.read_bytes() for path in sorted(first_dir.rglob("*")) if path.is_file()
    }

    more, source, more_dir = render(tmp_path, project=project, first=5, count=2, name="more")

    assert [(s.sample_id, s.index) for s in more.samples] == [("sample-5", 5), ("sample-6", 6)]
    assert [o.output_id for o in more.outputs] == ["sample-5/9-0", "sample-6/9-0"]
    assert len(source.submitted) == 2
    assert set(realized_seeds(more)).isdisjoint(realized_seeds(first))
    assert len(set(realized_seeds(more))) == 2
    assert (more_dir / more.outputs[0].evidence.path).is_file()
    assert {p: p.read_bytes() for p in sorted(first_dir.rglob("*")) if p.is_file()} == snapshot


def test_a_sample_has_the_same_seed_whichever_request_renders_it(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    whole, _, _ = render(tmp_path, project=project, count=5, name="whole")
    tail, _, _ = render(tmp_path, project=project, first=3, count=3, name="tail")

    assert [s.index for s in tail.samples] == [3, 4, 5]
    assert realized_seeds(tail) == realized_seeds(whole)[2:]


def test_a_continuation_that_starts_after_one_never_submits_the_stored_seed_again(
    tmp_path: Path,
) -> None:
    result, _, _ = render(tmp_path, first=2, count=2)

    assert [s.index for s in result.samples] == [2, 3]
    assert STORED_SEED not in realized_seeds(result)


@pytest.mark.parametrize(("first", "count"), [(1, 0), (1, -2), (0, 1)])
def test_a_request_naming_no_valid_samples_is_refused_before_the_evidence_is_claimed(
    tmp_path: Path, first: int, count: int
) -> None:
    project = workflow_project(tmp_path)
    request = execution_request(
        project, tmp_path / "evidence", first_sample_index=first, count=count
    )

    with pytest.raises(ComfyOptError) as raised:
        make_plugin().execute(request)

    assert raised.value.code == "invalid_sampling"
    assert not (tmp_path / "evidence").exists()


# R5: evidence and status


def test_the_status_record_lists_every_samples_slots_and_seeds(tmp_path: Path) -> None:
    result, _, evidence_dir = render(tmp_path, count=3)

    document = status(evidence_dir)
    assert document["state"] == "complete"
    assert [slot["output_id"] for slot in document["slots"]] == [
        "sample-1/9-0",
        "sample-2/9-0",
        "sample-3/9-0",
    ]
    assert {slot["status"] for slot in document["slots"]} == {"decoded"}
    assert [
        (entry["sample_id"], entry["index"], entry["seeds"]) for entry in document["samples"]
    ] == [(s.sample_id, s.index, s.realized_inputs) for s in result.samples]


def test_project_images_are_uploaded_once_for_all_samples(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    (project / "input").mkdir()
    (project / "input" / "photo.png").write_bytes(png_bytes(16, 16))
    edit_workflow(project, lambda w: w.update({"10": LOADER}))

    _, source, evidence_dir = render(tmp_path, project=project, count=3)

    assert len(source.uploads) == 1
    stored = source.uploads[0][1]
    named = [graph["10"]["inputs"]["image"] for graph in source.submitted]
    assert named == [f"stored-{stored}"] * 3
    assert len(status(evidence_dir)["uploads"]) == 1


def test_every_wait_stays_inside_the_one_request_deadline(tmp_path: Path) -> None:
    project = workflow_project(tmp_path)
    source = FakeRunSource()
    request = execution_request(
        project, tmp_path / "evidence", count=3, deadline_seconds=30.0
    )

    make_plugin(source).execute(request)

    assert len(source.timeouts) == 3
    assert all(0 < timeout <= 30.0 for timeout in source.timeouts)
    assert source.timeouts == sorted(source.timeouts, reverse=True)


# R6: a fault confined to one sample


def test_a_sample_that_fails_to_run_leaves_the_others_rendered(tmp_path: Path) -> None:
    error = ExecutionError("3", "KSampler", "out of memory", "OutOfMemoryError")
    outcomes = [
        RunOutcome("prompt-1", "success"),
        RunOutcome("prompt-1", "error", error),
        RunOutcome("prompt-1", "success"),
    ]

    result, source, evidence_dir = render(
        tmp_path, count=3, source=FakeRunSource(outcomes=outcomes)
    )

    assert len(source.submitted) == 3
    assert [s.sample_id for s in result.samples] == ["sample-1", "sample-2", "sample-3"]
    assert [o.sample_id for o in result.outputs] == ["sample-1", "sample-3"]
    [fact] = result.failures
    assert (fact.kind, fact.responsibility) == ("execution_error", "candidate")
    assert fact.subject is not None
    assert fact.subject.sample_id == "sample-2"
    document = status(evidence_dir)
    slots = {slot["output_id"]: slot["status"] for slot in document["slots"]}
    assert slots["sample-2/9-0"] == "missing"
    assert slots["sample-1/9-0"] == slots["sample-3/9-0"] == "decoded"
    assert document["state"] == "complete"


def test_a_sample_without_its_output_is_a_partial_output_while_others_remain(
    tmp_path: Path,
) -> None:
    source = FakeRunSource(
        outputs_by_run=[{"9": ("a.png",)}, {}, {"9": ("c.png",)}],
    )

    result, _, evidence_dir = render(tmp_path, count=3, source=source)

    assert [o.sample_id for o in result.outputs] == ["sample-1", "sample-3"]
    [fact] = result.failures
    assert fact.kind == "partial_output"
    assert fact.subject is not None
    assert (fact.subject.sample_id, fact.subject.output_id) == ("sample-2", "sample-2/9-0")
    assert status(evidence_dir)["state"] == "complete"


def test_every_sample_without_output_is_no_usable_output_for_each_slot(tmp_path: Path) -> None:
    result, _, evidence_dir = render(tmp_path, count=2, source=FakeRunSource(outputs={}))

    assert result.outputs == []
    assert [(f.kind, f.subject.output_id) for f in result.failures if f.subject] == [
        ("no_usable_output", "sample-1/9-0"),
        ("no_usable_output", "sample-2/9-0"),
    ]
    assert status(evidence_dir)["state"] == "failed"
