"""Equip-agents slice 3, R4 and R8 (with slice 2, R2 and R5): the plugin describes the domain
well enough to render a request form."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from comfy_opt.plugin.settings import PluginSettings
from tests.support.plugin import make_plugin

ABSENT_HOOKS = [
    "execute",
    "discover",
    "analyze",
    "cancel",
    "extend_guidance",
    "execute_incrementally",
]


def test_description_names_the_package_and_a_revision() -> None:
    identity = make_plugin().describe().identity

    assert identity.plugin == "comfy-opt"
    assert identity.revision


def test_workflow_is_the_surface() -> None:
    assert make_plugin().describe().surface == ["workflow.json"]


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
    assert description.execution == "agent"


def test_no_environment_variable_is_declared_because_comfyui_url_has_a_default() -> None:
    assert make_plugin().describe().environment == []


def test_sampling_is_seeded_because_the_executor_can_draw_more_samples() -> None:
    description = make_plugin().describe()

    assert description.sampling == "seeded"
    assert description.execution_controls == {}


def test_configuration_publishes_one_schema_a_form_can_render() -> None:
    schema = make_plugin().describe().configuration

    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"frozen"}


def test_settings_default_to_no_frozen_inputs() -> None:
    assert PluginSettings().frozen == ()


def test_frozen_inputs_are_node_and_key_pairs() -> None:
    settings = PluginSettings.model_validate({"frozen": [{"node_id": 3, "key": "seed"}]})

    assert [(entry.node_id, entry.key) for entry in settings.frozen] == [("3", "seed")]


@pytest.mark.parametrize("key", ["frozenn", "api_key", "model_endpoint"])
def test_an_unknown_key_is_refused_by_name(key: str) -> None:
    with pytest.raises(ValidationError) as refused:
        PluginSettings.model_validate({key: "x"})

    assert [error["loc"] for error in refused.value.errors()] == [(key,)]


def test_sample_count_is_no_longer_a_setting_because_optimus_owns_it() -> None:
    """A value the removed field would have accepted is refused as an unknown key."""
    with pytest.raises(ValidationError) as refused:
        PluginSettings.model_validate({"sample_count": 2})

    assert [(error["type"], error["loc"]) for error in refused.value.errors()] == [
        ("extra_forbidden", ("sample_count",))
    ]


@pytest.mark.parametrize("hook", ABSENT_HOOKS)
def test_the_class_lacks_the_hooks_agent_execution_does_not_use(hook: str) -> None:
    assert not hasattr(type(make_plugin()), hook)
