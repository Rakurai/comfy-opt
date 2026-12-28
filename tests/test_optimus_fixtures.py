"""S2-R1: the vendored Optimus fixtures come from the commit the `clo` pin names."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_vendored_fixtures_record_the_commit_the_clo_pin_names() -> None:
    pin = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["uv"]["sources"]["clo"]
    record = (ROOT / "tests/fixtures/optimus/SOURCE.txt").read_text()

    assert re.search(rf"\b{pin['rev']}\b", record)
    assert (ROOT / "tests/fixtures/optimus/observation-request.json").is_file()
