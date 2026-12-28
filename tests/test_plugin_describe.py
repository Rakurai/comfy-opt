"""Equip-agents slice 3, R4 and R8 (with slice 2, R2 and R5): the plugin describes the domain
well enough to render a request form."""

from __future__ import annotations

from tests.support.plugin import make_plugin


def test_inputs_are_optional_supplied_images_and_an_optional_ui_export() -> None:
    inputs = {declared.name: declared for declared in make_plugin().describe().inputs}

    assert set(inputs) == {"images", "ui_export"}
    images, export = inputs["images"], inputs["ui_export"]
    assert (images.kind, images.multiple, images.destination, images.required) == (
        "file",
        True,
        None,
        False,
    )
    assert images.media_types
    assert all(media_type.startswith("image/") for media_type in images.media_types)
    assert (export.kind, export.multiple, export.destination, export.required) == (
        "file",
        False,
        "ui-export/workflow.json",
        False,
    )
    assert export.media_types == ["application/json"]


def test_the_workflow_is_the_artifact_and_the_plugin_declares_agent_execution() -> None:
    description = make_plugin().describe()

    assert description.artifact == "workflow.json"
    assert description.surface == ["workflow.json"]
    assert description.execution == "agent"
    assert description.sampling == "seeded"
