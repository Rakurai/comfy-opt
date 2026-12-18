"""R6: the run directory claims its id, and the status and manifest replace atomically."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.run_files import (
    EVALUATIONS_DIR,
    MANIFEST_FILE,
    STATUS_FILE,
    RunDirectory,
    mint_run_id,
    validate_run_id,
)
from comfy_opt.core.run_record import (
    LAYOUT_VERSION,
    EvaluatorComponents,
    EvaluatorInfo,
    Failure,
    ResultsManifest,
)


def a_manifest(run_id: str = "r1") -> ResultsManifest:
    return ResultsManifest(
        run_id=run_id,
        state="complete",
        graph_sha256="g" * 64,
        evaluator=EvaluatorInfo(
            version="pipeline-1",
            kind="pipeline",
            components=EvaluatorComponents(
                analyst="none", analyst_model=None, analyst_prompt_version=None, metrics="m-1"
            ),
        ),
        replicas=(),
        aggregates={"weighted_blend": 0.0},
        references=(),
        failure=None,
        prose={},
    )


@pytest.mark.parametrize("good", ["r1", "eval-2026.12_14-ab", "A" * 64, "9"])
def test_a_well_formed_run_id_is_accepted_unchanged(good: str) -> None:
    assert validate_run_id(good) == good


@pytest.mark.parametrize(
    "bad", ["", ".", "..", "-x", ".hidden", "a/b", "a\\b", "a b", "A" * 65, "r1\n", "é"]
)
def test_a_malformed_run_id_is_refused(bad: str) -> None:
    with pytest.raises(ComfyOptError) as raised:
        validate_run_id(bad)
    assert raised.value.code == "invalid_run_id"


def test_minted_ids_are_valid_sort_by_time_and_differ_per_call() -> None:
    early = mint_run_id(datetime(2026, 12, 14, 9, 0, 0, tzinfo=UTC))
    later = mint_run_id(datetime(2026, 12, 14, 10, 0, 0, tzinfo=UTC))

    assert validate_run_id(early) == early
    assert early < later
    assert len({mint_run_id() for _ in range(50)}) == 50


def test_creating_a_run_claims_its_directory_and_writes_a_running_status(tmp_path: Path) -> None:
    run = RunDirectory.create(tmp_path / "output", "r1")

    assert run.path == tmp_path / "output" / EVALUATIONS_DIR / "r1"
    status = json.loads((run.path / STATUS_FILE).read_text())
    assert status["layout_version"] == LAYOUT_VERSION
    assert (status["run_id"], status["state"], status["failure"]) == ("r1", "running", None)
    assert status["started_at"] and status["updated_at"]


def test_a_reused_id_is_refused_and_leaves_the_first_run_untouched(tmp_path: Path) -> None:
    first = RunDirectory.create(tmp_path, "r1")
    first.write_status("complete")
    before = (first.path / STATUS_FILE).read_text()

    with pytest.raises(ComfyOptError) as raised:
        RunDirectory.create(tmp_path, "r1")

    assert raised.value.code == "run_id_reused"
    assert (first.path / STATUS_FILE).read_text() == before


def test_status_moves_to_complete_or_failed_and_keeps_its_start_time(tmp_path: Path) -> None:
    run = RunDirectory.create(tmp_path, "r1")
    started = run.read_status().started_at

    run.write_status("failed", Failure(phase="submit", code="comfy_rejected", message="bad graph"))

    status = run.read_status()
    assert status.state == "failed"
    assert status.started_at == started
    assert status.failure is not None and status.failure.phase == "submit"
    assert json.loads((run.path / STATUS_FILE).read_text())["state"] == "failed"


def test_a_run_can_be_reopened_from_its_path(tmp_path: Path) -> None:
    run = RunDirectory.create(tmp_path, "r1")
    run.write_status("failed", Failure(code="invalid_bindings", message="m"))

    reopened = RunDirectory.open(run.path)

    assert reopened.run_id == "r1"
    assert reopened.read_status().state == "failed"


def test_a_write_that_cannot_serialize_leaves_the_previous_file_whole(tmp_path: Path) -> None:
    run = RunDirectory.create(tmp_path, "r1")
    run.write_manifest(a_manifest())
    before = (run.path / MANIFEST_FILE).read_text()

    broken = a_manifest().model_copy(update={"prose": {"x": object()}})
    with pytest.raises(Exception):  # noqa: B017 - any serialization failure
        run.write_manifest(broken)

    assert (run.path / MANIFEST_FILE).read_text() == before
    assert sorted(p.name for p in run.path.iterdir()) == [MANIFEST_FILE, STATUS_FILE]


def test_each_output_slot_has_its_own_created_directory_inside_the_run(tmp_path: Path) -> None:
    run = RunDirectory.create(tmp_path, "r1")

    first = run.output_dir(0, "9", 0)
    second = run.output_dir(0, "9", 1)
    third = run.output_dir(0, "20", 0)

    assert len({first, second, third}) == 3
    for directory in (first, second, third):
        assert directory.is_dir()
        assert directory.resolve().is_relative_to(run.path.resolve())


def test_logs_are_retained_and_named_relative_to_the_run(tmp_path: Path) -> None:
    run = RunDirectory.create(tmp_path, "r1")

    name = run.write_logs("one\ntwo\n")

    assert (run.path / name).read_text() == "one\ntwo\n"
    assert not Path(name).is_absolute()


# An iteration's run directory is the output directory optimus supplies and may already hold
# other files, so the claim is the exclusive creation of `status.json`, not of the directory.


def test_claiming_a_directory_that_holds_only_other_files_writes_a_running_status(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "clo" / "output" / "r1" / "exp-001"
    directory.mkdir(parents=True)
    (directory / "notes.txt").write_text("kept\n")

    run = RunDirectory.claim(directory)

    assert (run.path, run.run_id) == (directory, "exp-001")
    assert run.read_status().state == "running"
    assert (directory / "notes.txt").read_text() == "kept\n"


def test_claiming_a_directory_that_does_not_exist_creates_it_and_its_parents(
    tmp_path: Path,
) -> None:
    run = RunDirectory.claim(tmp_path / "a" / "b" / "baseline")

    assert run.read_status().run_id == "baseline"


def test_claiming_a_directory_whose_run_was_started_is_refused_and_leaves_it_alone(
    tmp_path: Path,
) -> None:
    first = RunDirectory.claim(tmp_path / "exp-001")
    first.write_status("complete")
    before = (first.path / STATUS_FILE).read_text()

    with pytest.raises(ComfyOptError) as raised:
        RunDirectory.claim(tmp_path / "exp-001")

    assert raised.value.code == "run_id_reused"
    assert (first.path / STATUS_FILE).read_text() == before


def test_a_directory_whose_name_is_not_a_run_id_is_refused_before_anything_is_written(
    tmp_path: Path,
) -> None:
    with pytest.raises(ComfyOptError) as raised:
        RunDirectory.claim(tmp_path / "-bad name")

    assert raised.value.code == "invalid_run_id"
    assert not (tmp_path / "-bad name").exists()


def test_creating_a_run_in_an_existing_directory_is_refused_and_keeps_its_files(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "evaluations" / "r1"
    directory.mkdir(parents=True)
    (directory / MANIFEST_FILE).write_text("finished run")

    with pytest.raises(ComfyOptError) as raised:
        RunDirectory.create(tmp_path, "r1")

    assert raised.value.code == "run_id_reused"
    assert (directory / MANIFEST_FILE).read_text() == "finished run"
