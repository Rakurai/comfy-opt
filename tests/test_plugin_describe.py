"""S1-R2 to S1-R4: the plugin describes the domain well enough to render a request form.

Optimus has no loader that can use this class yet, so the hooks are called directly.
"""

from __future__ import annotations

from importlib import metadata

import pytest
from comfy_opt.plugin.settings import PluginSettings  # type: ignore[import-untyped]
from pydantic import ValidationError

from tests.support.plugin import make_plugin

ABSENT_HOOKS = [
    "execute",
    "guidance",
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


def test_inputs_are_project_images_and_an_optional_ui_export() -> None:
    inputs = {declared.name: declared for declared in make_plugin().describe().inputs}

    assert set(inputs) == {"images", "ui_export"}
    images, export = inputs["images"], inputs["ui_export"]
    assert (images.kind, images.destination, images.required) == ("directory", "input", False)
    assert images.media_types
    assert all(media_type.startswith("image/") for media_type in images.media_types)
    assert (export.kind, export.destination, export.required) == ("file", "ui-export", False)
    assert export.media_types == ["application/json"]


def test_comfyui_url_is_an_optional_plain_variable_attributed_to_execute() -> None:
    [url] = make_plugin().describe().environment

    assert url.name == "COMFYUI_URL"
    assert (url.required, url.secret, url.hooks) == (False, False, ["execute"])


def test_sampling_is_a_single_realization_with_no_execution_controls() -> None:
    description = make_plugin().describe()

    assert description.sampling == "single_realization"
    assert description.execution_controls == []


def test_configuration_publishes_one_schema_a_form_can_render() -> None:
    [schema] = make_plugin().describe().configuration

    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"frozen", "sample_count"}
    count = schema["properties"]["sample_count"]
    assert count["type"] == "integer"
    assert count["minimum"] >= 1
    assert count["minimum"] <= count["default"] <= count["maximum"]


def test_settings_default_to_no_frozen_inputs_and_the_published_sample_count() -> None:
    [schema] = make_plugin().describe().configuration

    settings = PluginSettings()

    assert settings.frozen == ()
    assert settings.sample_count == schema["properties"]["sample_count"]["default"]


def test_frozen_inputs_are_node_and_key_pairs() -> None:
    settings = PluginSettings.model_validate({"frozen": [{"node_id": 3, "key": "seed"}]})

    assert [(entry.node_id, entry.key) for entry in settings.frozen] == [("3", "seed")]


@pytest.mark.parametrize("key", ["frozenn", "api_key", "model_endpoint"])
def test_an_unknown_key_is_refused_by_name(key: str) -> None:
    with pytest.raises(ValidationError) as refused:
        PluginSettings.model_validate({key: "x"})

    assert [error["loc"] for error in refused.value.errors()] == [(key,)]


def test_a_sample_count_outside_the_published_bounds_is_refused_by_name() -> None:
    [schema] = make_plugin().describe().configuration
    above = schema["properties"]["sample_count"]["maximum"] + 1

    for value in (0, above):
        with pytest.raises(ValidationError) as refused:
            PluginSettings.model_validate({"sample_count": value})
        assert [error["loc"] for error in refused.value.errors()] == [("sample_count",)]


@pytest.mark.parametrize("hook", ABSENT_HOOKS)
def test_the_class_has_no_hook_beyond_describe_and_check(hook: str) -> None:
    assert not hasattr(type(make_plugin()), hook)


def test_clo_cannot_load_the_plugin_through_the_platforms_entry_point() -> None:
    targets = [point.value for point in metadata.entry_points(group="clo.platforms")]

    assert targets
    assert not any(target.startswith("comfy_opt.plugin") for target in targets)
