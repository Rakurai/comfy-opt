"""R3 and R4: optimus's scaffold check on a project, through the adapter.

`adapter.scaffold_check(plugin_dir, manifest, env)` is the hook optimus's `clo scaffold-check`
calls; `env` holds only the declared probe names that are set. It probes ComfyUI through the
facade first: with ComfyUI unreachable it returns the one unreachable error and checks nothing
else, so no listing is asked for. Otherwise it reports
every error finding of the file-only checks plus the declared-model-file check, as optimus's
`ValidationError` carrying the finding's rule as `category` and its file as `path`.
Warnings are not scaffold errors. The check never writes to the target.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from comfy_opt.comfy_client import ComfyUnreachableError
from comfy_opt.core.errors import ComfyOptError
from tests.support.adapter import make_adapter, optimus_context
from tests.support.models import FakeModelSource, ModelConnector, installed, sd15_installed
from tests.support.targets import t2i_project

runner = CliRunner()


@pytest.fixture
def target(tmp_path: Path, isolated_git: None, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    return t2i_project(tmp_path)


def check(
    target: Path, connector: ModelConnector, env: dict[str, str] | None = None
) -> list[Any]:
    adapter = make_adapter(connector)
    return list(adapter.scaffold_check(target, optimus_context(target).manifest, env or {}))


def ruin_workflow(target: Path) -> None:
    (target / "workflow.json").write_text("{not json")


def reachable(models: Any = None) -> ModelConnector:
    return ModelConnector(FakeModelSource(models if models is not None else sd15_installed()))


def test_a_declared_model_file_comfyui_lacks_is_reported(target: Path) -> None:
    [error] = check(target, reachable(installed(checkpoints=("other.safetensors",))))

    assert error.category == "model_file_missing"
    assert error.path == "workflow.json"
    assert "v1-5-pruned-emaonly.safetensors" in error.message


def test_unreachable_comfyui_is_the_one_error_and_nothing_else_is_checked(target: Path) -> None:
    ruin_workflow(target)
    source = FakeModelSource(down=ComfyUnreachableError("get_system_stats call failed"))

    [error] = check(target, ModelConnector(source))

    assert error.category == "comfy_unreachable"
    assert "unreachable" in error.message.lower()
    assert "localhost:8188" in error.message
    assert (source.probed, source.listed) == (1, 0)


def test_a_listing_that_cannot_be_decided_is_an_error_not_a_pass_or_a_missing_model(
    target: Path,
) -> None:
    unclear = ComfyOptError(
        "comfy_response_unrecognized", "list_local_models answered with a partial listing"
    )

    source = FakeModelSource(listing_error=unclear)

    [error] = check(target, ModelConnector(source))

    assert error.category == "comfy_response_unrecognized"
    assert (source.probed, source.listed) == (1, 1)
