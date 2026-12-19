"""R2: each retained output is hashed and decode-probed; the probe interprets nothing else."""

from __future__ import annotations

import hashlib
from pathlib import Path

from comfy_opt.core.media import probe_image
from tests.support.png import png_bytes


def test_a_whole_image_decodes_with_its_size_and_the_hash_of_its_bytes(tmp_path: Path) -> None:
    path = tmp_path / "ok.png"
    path.write_bytes(png_bytes(8, 4))

    probe = probe_image(path)

    assert probe.decoded is True
    assert (probe.width, probe.height, probe.error) == (8, 4, None)
    assert probe.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
