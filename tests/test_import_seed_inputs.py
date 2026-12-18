"""Import reports the editable seed inputs of the converted graph, so an operator can pin them.

Driven through the `import` command with a fake catalog source, then through `clo evaluate` with a
scripted facade: the expected identities are written by hand from the fixture workflow, and the
consumer half applies the reported identities as goal pins and reads the submitted graphs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from comfy_opt.cli import CliDeps, app
from tests.support.catalogs import catalog, node_spec, t2i_catalog, widget
from tests.support.checks import write_goal
from tests.support.fakes import Connector, FakeCatalogSource
from tests.support.goals import axis
from tests.support.run_source import FakeRunSource
from tests.support.standalone import evaluated, use
from tests.support.ui import load_fixture, ui_node, ui_workflow

pytestmark = pytest.mark.usefixtures("isolated_git")

CHOSEN_SEED = 424242
SAMPLER_SEED = {"node_id": "3", "key": "seed"}
NOISE_SEED = {"node_id": "11", "key": "noise_value"}

# Only the catalog marks `noise_value` as a seed input; `strength` is an ordinary integer.
RANDOM_NOISE = node_spec(
    "RandomNoise", widget("noise_value", control_after_generate=True), widget("strength")
)


def with_random_noise() -> Any:
    """The fixture workflow plus a custom node whose seed input the catalog alone identifies."""
    workflow = load_fixture("t2i_ui.json")
    workflow["nodes"].append(ui_node(11, "RandomNoise", widgets=[5, "fixed", 5]))
    return workflow


def import_workflow_json(
    tmp_path: Path, workflow: Any, source: FakeCatalogSource
) -> dict[str, Any]:
    path = tmp_path / "workflow.json"
    path.write_text(json.dumps(workflow))
    result = CliRunner().invoke(
        app,
        ["import", str(path), str(tmp_path / "experiment")],
        obj=CliDeps(connect=Connector(source)),
    )
    assert result.exit_code == 0, result.stderr
    payload: dict[str, Any] = json.loads(result.stdout)
    return payload


def custom_catalog_source() -> FakeCatalogSource:
    return FakeCatalogSource(catalog(RANDOM_NOISE, *t2i_catalog().nodes.values()))


def test_import_reports_the_conventional_and_the_catalog_only_seed_once_each(
    tmp_path: Path,
) -> None:
    source = custom_catalog_source()

    payload = import_workflow_json(tmp_path, with_random_noise(), source)

    assert set(payload) == {"target", "commit", "nodes", "findings", "seed_inputs"}
    assert payload["nodes"] == 8
    def identity(entry: dict[str, str]) -> tuple[str, str]:
        return (entry["node_id"], entry["key"])

    reported = sorted(payload["seed_inputs"], key=identity)
    assert reported == sorted([SAMPLER_SEED, NOISE_SEED], key=identity)
    assert len(source.requested) == 1


def test_a_workflow_with_no_seed_input_reports_an_empty_array(tmp_path: Path) -> None:
    workflow = ui_workflow(
        [ui_node(1, "CheckpointLoaderSimple", widgets=["v1-5-pruned-emaonly.safetensors"])], []
    )

    payload = import_workflow_json(tmp_path, workflow, FakeCatalogSource(t2i_catalog()))

    assert payload["seed_inputs"] == []


def test_the_reported_identities_pin_every_seed_to_one_chosen_value_in_one_replica(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("COMFYUI_URL", raising=False)
    monkeypatch.delenv("COMFY_OPT_RUN_ID", raising=False)
    payload = import_workflow_json(tmp_path, with_random_noise(), custom_catalog_source())
    pins = [{**entry, "value": CHOSEN_SEED} for entry in payload["seed_inputs"]]
    write_goal(Path(payload["target"]), axes=[axis("quality", 1)], pinned_inputs=pins)
    source = FakeRunSource(catalog=catalog(RANDOM_NOISE, *t2i_catalog().nodes.values()))
    use(monkeypatch, source)

    _, manifest = evaluated(Path(payload["target"]))

    [submitted] = source.submitted
    assert submitted["3"]["inputs"]["seed"] == CHOSEN_SEED
    assert submitted["11"]["inputs"]["noise_value"] == CHOSEN_SEED
    assert submitted["11"]["inputs"]["strength"] == 5
    assert manifest["seed_strategy"] == {"label": "goal_pinned", "source": "goal_pin"}
    assert [replica["seeds"] for replica in manifest["replicas"]] == [
        {"3.seed": CHOSEN_SEED, "11.noise_value": CHOSEN_SEED}
    ]
