"""E19: a source run's manifest is input, not evidence of what is on disk.

`comfy-opt rescore` sends retained images to the analyst endpoint, so it checks every decoded
output it would send before it claims a run or makes a request: the retained path is relative,
inside the run's `outputs/` directory and the one its identity names; the file's bytes are the
bytes the manifest hashed and still decode. Any disagreement refuses the whole command with a
structured error. A source it cannot read, or one with nothing decoded, is refused the same way.
Nothing is claimed and nothing is sent in any refusal.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.support.analyst_endpoint import FakeAnalystEndpoint
from tests.support.checks import fresh_target, write_goal
from tests.support.goals import axis
from tests.support.optimize import FRONTIER_KEY_ENV, LOCAL_KEY_ENV
from tests.support.png import png_bytes, truncated_png
from tests.support.rescore import (
    edit_manifest,
    manifest_of,
    outputs_of,
    refused,
    render,
    rescore,
    run_names,
    sha256,
    tree,
)
from tests.support.run_source import FakeRunSource

pytestmark = pytest.mark.usefixtures("isolated_git")

LAST = 3  # the last output in manifest order: replica 3's, so earlier outputs are valid
MANIFEST_TEXT = "THE-MANIFEST-TEXT-77"

type Tamper = Callable[[Path, Path], None]


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("COMFYUI_URL", "COMFY_OPT_RUN_ID", LOCAL_KEY_ENV, FRONTIER_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    target = fresh_target(tmp_path)
    write_goal(target, axes=[axis("adherence", 3), axis("realism", 1)])
    return target


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    """A valid image that is not in any run: what a hostile manifest would point at."""
    path = tmp_path / "outside.png"
    path.write_bytes(png_bytes(colour=(9, 9, 9)))
    return path


def retarget(run: Path, index: int, file: str | None, data: bytes | None) -> None:
    """Point the n-th output at `file` and give it the hash of `data` (none for no hash)."""

    def change(manifest: dict[str, Any]) -> None:
        output = outputs_of(manifest)[index]
        output["file"] = file
        output["sha256"] = None if data is None else sha256(data)

    edit_manifest(run, change)


def retained(run: Path, index: int = LAST) -> Path:
    return run / str(outputs_of(manifest_of(run))[index]["file"])


def set_identity(run: Path, key: str, value: object) -> None:
    def change(manifest: dict[str, Any]) -> None:
        outputs_of(manifest)[LAST]["identity"][key] = value

    edit_manifest(run, change)


def absolute_path(run: Path, outside: Path) -> None:
    retarget(run, LAST, str(outside), outside.read_bytes())


def parent_traversal(run: Path, outside: Path) -> None:
    retarget(run, LAST, os.path.relpath(outside, run), outside.read_bytes())


def traversal_from_outputs(run: Path, outside: Path) -> None:
    relative = os.path.relpath(outside, run / "outputs")
    retarget(run, LAST, f"outputs/{relative}", outside.read_bytes())


def beside_the_outputs(run: Path, outside: Path) -> None:
    (run / "analysis").mkdir(exist_ok=True)
    (run / "analysis" / "stray.png").write_bytes(outside.read_bytes())
    retarget(run, LAST, "analysis/stray.png", outside.read_bytes())


def symlink_out(run: Path, outside: Path) -> None:
    file = retained(run)
    file.unlink()
    file.symlink_to(outside)
    retarget(run, LAST, str(file.relative_to(run)), outside.read_bytes())


def another_slots_file(run: Path, outside: Path) -> None:
    other = retained(run, 2)
    retarget(run, LAST, str(other.relative_to(run)), other.read_bytes())


def identity_replica_disagrees(run: Path, outside: Path) -> None:
    set_identity(run, "replica_index", 9)


def identity_run_id_malformed(run: Path, outside: Path) -> None:
    set_identity(run, "run_id", "../evil")


def identity_run_id_foreign(run: Path, outside: Path) -> None:
    set_identity(run, "run_id", "someone-else")


def altered_bytes(run: Path, outside: Path) -> None:
    retained(run).write_bytes(png_bytes(colour=(1, 2, 3)))


def forged_hash_over_non_image(run: Path, outside: Path) -> None:
    junk = b"this is not an image"
    retained(run).write_bytes(junk)
    retarget(run, LAST, str(retained(run).relative_to(run)), junk)


def file_gone(run: Path, outside: Path) -> None:
    retained(run).unlink()


def no_hash(run: Path, outside: Path) -> None:
    retarget(run, LAST, str(retained(run).relative_to(run)), None)


def no_file(run: Path, outside: Path) -> None:
    retarget(run, LAST, None, None)


UNTRUSTED: dict[str, Tamper] = {
    "absolute_path": absolute_path,
    "parent_traversal": parent_traversal,
    "traversal_from_outputs": traversal_from_outputs,
    "beside_the_outputs": beside_the_outputs,
    "symlink_out": symlink_out,
    "another_slots_file": another_slots_file,
    "identity_replica_disagrees": identity_replica_disagrees,
    "identity_run_id_malformed": identity_run_id_malformed,
    "identity_run_id_foreign": identity_run_id_foreign,
    "altered_bytes": altered_bytes,
    "forged_hash_over_non_image": forged_hash_over_non_image,
    "file_gone": file_gone,
    "no_hash": no_hash,
    "no_file": no_file,
}


@pytest.mark.parametrize("tamper", UNTRUSTED.values(), ids=UNTRUSTED.keys())
def test_an_output_the_manifest_does_not_vouch_for_refuses_the_command_before_any_transmission(
    target: Path, monkeypatch: pytest.MonkeyPatch, outside: Path, tamper: Tamper
) -> None:
    source = render(target, monkeypatch)
    tamper(source, outside)
    before = tree(source)
    endpoint = FakeAnalystEndpoint()

    result = rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=endpoint)

    refused(result, "source_run_untrusted")
    assert endpoint.requests == []
    assert run_names(target) == ["render-1"]
    assert tree(source) == before


def test_a_refusal_names_the_slot_it_could_not_trust_and_carries_no_file_content(
    target: Path, monkeypatch: pytest.MonkeyPatch, outside: Path
) -> None:
    source = render(target, monkeypatch)
    altered_bytes(source, outside)

    result = rescore(target, source, monkeypatch, run_id="rescored-1")

    error = refused(result, "source_run_untrusted")
    assert error["details"]["slot"] == "replica-3/9-0"


# A source that cannot be read


def missing_directory(run: Path, tmp_path: Path) -> Path:
    return tmp_path / "nowhere"


def a_file(run: Path, tmp_path: Path) -> Path:
    path = tmp_path / "a-file.txt"
    path.write_text("not a run directory")
    return path


def no_manifest(run: Path, tmp_path: Path) -> Path:
    (run / "manifest.json").unlink()
    return run


def not_json(run: Path, tmp_path: Path) -> Path:
    (run / "manifest.json").write_text(f"{{ {MANIFEST_TEXT}")
    return run


def not_an_object(run: Path, tmp_path: Path) -> Path:
    (run / "manifest.json").write_text("[]")
    return run


def wrong_shape(run: Path, tmp_path: Path) -> Path:
    (run / "manifest.json").write_text(
        f'{{"layout_version": 1, "run_id": 5, "state": "{MANIFEST_TEXT}"}}'
    )
    return run


def a_later_layout(run: Path, tmp_path: Path) -> Path:
    edit_manifest(run, lambda manifest: manifest.update(layout_version=2))
    return run


UNREADABLE: dict[str, Callable[[Path, Path], Path]] = {
    "missing_directory": missing_directory,
    "a_file": a_file,
    "no_manifest": no_manifest,
    "not_json": not_json,
    "not_an_object": not_an_object,
    "wrong_shape": wrong_shape,
    "a_later_layout": a_later_layout,
}


@pytest.mark.parametrize("damage", UNREADABLE.values(), ids=UNREADABLE.keys())
def test_a_source_without_a_readable_manifest_is_refused_with_a_structured_error(
    target: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, damage: Callable[..., Path]
) -> None:
    source = render(target, monkeypatch)
    endpoint = FakeAnalystEndpoint()
    given = damage(source, tmp_path)

    result = rescore(target, given, monkeypatch, run_id="rescored-1", endpoint=endpoint)

    refused(result, "source_run_unreadable")
    assert MANIFEST_TEXT not in result.stderr
    assert endpoint.requests == []
    assert run_names(target) == ["render-1"]


# A source with nothing to score


def all_slots_missing(target: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return render(target, monkeypatch, FakeRunSource(outputs={"9": ()}), run_id="empty-1")


def only_undecodable(target: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    source = FakeRunSource(outputs={"9": ("t.png",)}, file_bytes={"t.png": truncated_png()})
    return render(target, monkeypatch, source, run_id="empty-1")


def decoded_flags_cleared(target: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    source = render(target, monkeypatch, run_id="empty-1")

    def clear(manifest: dict[str, Any]) -> None:
        for output in outputs_of(manifest):
            output["decoded"] = False

    edit_manifest(source, clear)
    return source


def no_replicas(target: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    source = render(target, monkeypatch, run_id="empty-1")
    edit_manifest(source, lambda manifest: manifest.update(replicas=[]))
    return source


EMPTY: dict[str, Callable[[Path, pytest.MonkeyPatch], Path]] = {
    "all_slots_missing": all_slots_missing,
    "only_undecodable": only_undecodable,
    "decoded_flags_cleared": decoded_flags_cleared,
    "no_replicas": no_replicas,
}


@pytest.mark.parametrize("make", EMPTY.values(), ids=EMPTY.keys())
def test_a_source_with_no_decoded_output_is_refused_with_a_structured_error(
    target: Path, monkeypatch: pytest.MonkeyPatch, make: Callable[..., Path]
) -> None:
    source = make(target, monkeypatch)
    before = tree(source)
    endpoint = FakeAnalystEndpoint()

    result = rescore(target, source, monkeypatch, run_id="rescored-1", endpoint=endpoint)

    refused(result, "source_run_no_outputs")
    assert endpoint.requests == []
    assert run_names(target) == ["empty-1"]
    assert tree(source) == before
