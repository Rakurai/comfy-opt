"""Live import against a running ComfyUI. Run only on the engineer's authorization."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from comfy_opt.cli import app

pytestmark = pytest.mark.smoke


def test_live_import_produces_a_non_empty_template(tmp_path: Path) -> None:
    workflow = os.environ.get("COMFY_OPT_SMOKE_WORKFLOW")
    if not workflow:
        pytest.fail("Set COMFY_OPT_SMOKE_WORKFLOW to a UI-format workflow file")
    target = tmp_path / "experiment"

    result = CliRunner().invoke(app, ["import", workflow, str(target)])

    assert result.exit_code == 0, result.stderr
    assert json.loads((target / "template.json").read_text())
