"""R4: the evidence layout stores, references and re-reads an attempt's files.

Pure file-system tests: no ComfyUI and no plugin.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import pytest
from clo.models.plugin import EvidenceReference

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.plugin.evidence import (
    Slot,
    StatusRecord,
    claim,
    read_status,
    store_output,
    verify_reference,
    write_status,
)
from tests.support.png import png_bytes


def stored(tmp_path: Path) -> tuple[Path, EvidenceReference]:
    evidence_dir = tmp_path / "evidence"
    return evidence_dir, store_output(evidence_dir, 1, "9", 0, "a.png", png_bytes())


def test_a_stored_output_has_a_relative_reference_with_its_digest_and_media_type(
    tmp_path: Path,
) -> None:
    evidence_dir, reference = stored(tmp_path)

    assert reference.path == "outputs/sample-1/9-0/a.png"
    assert reference.media_type == "image/png"
    assert reference.digest == "sha256:" + hashlib.sha256(png_bytes()).hexdigest()
    assert (evidence_dir / reference.path).read_bytes() == png_bytes()
    assert verify_reference(evidence_dir, reference) == "ok"


def test_the_media_type_comes_from_the_bytes_not_the_file_name(tmp_path: Path) -> None:
    # Breaks an implementation that guesses from the extension alone.
    reference = store_output(tmp_path, 1, "9", 0, "misnamed.jpg", png_bytes())

    assert reference.media_type == "image/png"


def test_a_changed_file_is_mismatched_and_a_removed_one_is_missing(tmp_path: Path) -> None:
    # Breaks an implementation that only checks the file exists.
    evidence_dir, reference = stored(tmp_path)
    target = evidence_dir / reference.path

    target.write_bytes(png_bytes(colour=(1, 2, 3)))
    assert verify_reference(evidence_dir, reference) == "mismatched"

    target.unlink()
    assert verify_reference(evidence_dir, reference) == "missing"


def test_a_path_that_names_a_directory_is_unreadable_not_missing(tmp_path: Path) -> None:
    # Breaks an implementation that maps every OSError to "missing".
    evidence_dir, reference = stored(tmp_path)
    directory = reference.model_copy(update={"path": "outputs/sample-1/9-0"})

    assert verify_reference(evidence_dir, directory) == "unreadable"


@pytest.mark.parametrize(
    "update",
    [
        {"digest": "md5:" + "0" * 32},
        {"media_type": "application/pdf"},
    ],
)
def test_a_digest_algorithm_or_media_type_the_reader_cannot_handle_is_unsupported(
    tmp_path: Path, update: dict[str, str]
) -> None:
    # Breaks an implementation that compares the digest string and calls any difference a mismatch.
    evidence_dir, reference = stored(tmp_path)

    assert verify_reference(evidence_dir, reference.model_copy(update=update)) == "unsupported"


@pytest.mark.parametrize("path", ["../outside.png", "outputs/../../outside.png", "/etc/hosts", ""])
def test_a_reference_path_that_is_absolute_or_escapes_is_never_read(
    tmp_path: Path, path: str
) -> None:
    # Breaks an implementation that joins the path and reads it, even though the file is real.
    evidence_dir, reference = stored(tmp_path)
    (tmp_path / "outside.png").write_bytes(png_bytes())
    escaping = reference.model_copy(update={"path": path})

    assert verify_reference(evidence_dir, escaping) == "unreadable"


def test_a_link_leading_out_of_the_directory_is_never_read(tmp_path: Path) -> None:
    # Breaks an implementation that checks the text of the path but not where it resolves.
    evidence_dir, reference = stored(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(png_bytes())
    link = evidence_dir / "outputs" / "link.png"
    link.symlink_to(outside)
    linked = reference.model_copy(update={"path": "outputs/link.png"})

    assert verify_reference(evidence_dir, linked) == "unreadable"


@pytest.mark.parametrize("filename", ["../x.png", "a/b.png", "..", "", "a\\b.png"])
def test_storing_a_file_name_that_is_not_one_segment_is_refused(
    tmp_path: Path, filename: str
) -> None:
    # Breaks an implementation that writes wherever the name points.
    with pytest.raises(ComfyOptError):
        store_output(tmp_path / "evidence", 1, "9", 0, filename, png_bytes())

    assert not (tmp_path / "x.png").exists()
    assert not (tmp_path / "evidence" / "x.png").exists()


def test_a_node_id_that_is_not_one_segment_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ComfyOptError):
        store_output(tmp_path / "evidence", 1, "../9", 0, "a.png", png_bytes())


def test_a_stored_file_is_never_overwritten(tmp_path: Path) -> None:
    evidence_dir, reference = stored(tmp_path)

    with pytest.raises(FileExistsError):
        store_output(evidence_dir, 1, "9", 0, "a.png", png_bytes(colour=(1, 2, 3)))

    assert verify_reference(evidence_dir, reference) == "ok"


def test_claiming_writes_a_running_record(tmp_path: Path) -> None:
    evidence_dir = tmp_path / "evidence"

    claim(evidence_dir)

    assert read_status(evidence_dir) == StatusRecord(state="running")


def test_a_reused_directory_is_refused_and_its_record_kept(tmp_path: Path) -> None:
    # Breaks an implementation that claims by overwriting the record.
    evidence_dir = tmp_path / "evidence"
    claim(evidence_dir)
    write_status(evidence_dir, StatusRecord(state="complete"))
    before = (evidence_dir / "status.json").read_bytes()

    with pytest.raises(ComfyOptError) as raised:
        claim(evidence_dir)

    assert raised.value.code == "evidence_dir_reused"
    assert (evidence_dir / "status.json").read_bytes() == before


def test_the_record_round_trips_with_uploads_and_slots(tmp_path: Path) -> None:
    evidence_dir = tmp_path / "evidence"
    claim(evidence_dir)
    record = StatusRecord(
        state="complete",
        slots=(
            Slot(output_id="sample-1/9-0", node_id="9", output_index=0, status="decoded", path="p"),
            Slot(output_id="sample-1/10-0", node_id="10", output_index=0, status="missing"),
        ),
    )

    write_status(evidence_dir, record)

    assert read_status(evidence_dir) == record
    assert [p.name for p in evidence_dir.iterdir()] == ["status.json"]


def test_a_reader_never_sees_a_half_written_record(tmp_path: Path) -> None:
    # Breaks an implementation that truncates and rewrites status.json in place.
    evidence_dir = tmp_path / "evidence"
    claim(evidence_dir)
    big = StatusRecord(
        state="running",
        slots=tuple(
            Slot(output_id=f"sample-1/{n}-0", node_id=str(n), output_index=0, status="missing")
            for n in range(2000)
        ),
    )
    done = threading.Event()

    def writer() -> None:
        for _ in range(200):
            write_status(evidence_dir, big)
            write_status(evidence_dir, StatusRecord(state="complete"))
        done.set()

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        while not done.is_set():
            assert read_status(evidence_dir).state in {"running", "complete"}
    finally:
        thread.join()
