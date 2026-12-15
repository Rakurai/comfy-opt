"""R2: each retained output is hashed and decode-probed; the probe interprets nothing else."""

from __future__ import annotations

import hashlib
from pathlib import Path

from comfy_opt.core.media import probe_image
from tests.support.png import png_bytes, truncated_png


def test_a_whole_image_decodes_with_its_size_and_the_hash_of_its_bytes(tmp_path: Path) -> None:
    path = tmp_path / "ok.png"
    path.write_bytes(png_bytes(8, 4))

    probe = probe_image(path)

    assert probe.decoded is True
    assert (probe.width, probe.height, probe.error) == (8, 4, None)
    assert probe.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_truncated_image_is_hashed_and_not_decoded(tmp_path: Path) -> None:
    path = tmp_path / "cut.png"
    path.write_bytes(truncated_png())

    probe = probe_image(path)

    assert probe.decoded is False
    assert probe.error
    assert probe.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_bytes_that_are_not_an_image_are_hashed_and_not_decoded(tmp_path: Path) -> None:
    path = tmp_path / "text.png"
    path.write_bytes(b"not an image at all")

    probe = probe_image(path)

    assert probe.decoded is False
    assert probe.sha256 == hashlib.sha256(b"not an image at all").hexdigest()


def test_a_file_that_cannot_be_read_has_no_hash_and_does_not_raise(tmp_path: Path) -> None:
    probe = probe_image(tmp_path / "absent.png")

    assert probe.decoded is False
    assert probe.sha256 is None
    assert probe.error
