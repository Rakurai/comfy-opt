"""R1, R6: the plugin describes the domain and holds minimal base guidance for each role.

Optimus has no plugin loader at the pinned interface commit, so loadability is the
`DomainPlugin` protocol check. The description's declarations are the contract with Optimus.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest
from clo.models.plugin import (  # type: ignore[import-not-found]
    DomainPlugin,
    GuidanceContext,
    Role,
)
from comfy_opt.plugin.settings import PluginSettings  # type: ignore[import-untyped]
from pydantic import ValidationError

from tests.support.plugin import make_plugin

ROLES = get_args(Role)
EVALUATION_WORDS = re.compile(r"scor|evaluat|rubric|judg|metric|measur", re.IGNORECASE)


def test_plugin_satisfies_the_required_hooks() -> None:
    assert isinstance(make_plugin(), DomainPlugin)


def test_description_names_the_package_and_a_revision() -> None:
    identity = make_plugin().describe().identity

    assert identity.plugin == "comfy-opt"
    assert identity.revision


def test_workflow_is_the_artifact_and_the_surface() -> None:
    assert make_plugin().describe().surface == ["workflow.json"]


def test_project_images_are_a_directory_input_under_input() -> None:
    inputs = make_plugin().describe().inputs

    [images] = [declared for declared in inputs if declared.kind == "directory"]
    assert images.destination == "input"
    assert images.required is False
    assert all(media_type.startswith("image/") for media_type in images.media_types)


def test_comfyui_url_is_a_plain_variable_for_the_hooks_that_reach_comfyui() -> None:
    environment = {declared.name: declared for declared in make_plugin().describe().environment}

    url = environment["COMFYUI_URL"]
    assert url.secret is False
    assert url.required is False
    assert {"check", "execute"} <= set(url.hooks)


def test_sampling_is_declared_seeded() -> None:
    assert make_plugin().describe().sampling == "seeded"


def test_configuration_publishes_a_schema_that_forbids_unknown_keys() -> None:
    [schema] = make_plugin().describe().configuration

    assert schema["additionalProperties"] is False
    assert "frozen" in schema["properties"]


def test_configuration_with_an_unknown_key_is_refused_naming_the_key() -> None:
    with pytest.raises(ValidationError) as refused:
        PluginSettings.model_validate({"frozenn": []})

    assert [error["loc"] for error in refused.value.errors()] == [("frozenn",)]


def test_configuration_defaults_to_no_frozen_inputs() -> None:
    assert PluginSettings().frozen == ()


@pytest.mark.parametrize("role", ROLES)
def test_every_role_has_guidance_without_a_threshold(role: str, tmp_path: Path) -> None:
    context = GuidanceContext(project_dir=tmp_path, operation="change")

    text = make_plugin().guidance(role, context)

    assert text.strip()
    assert "threshold" not in text.lower()


def test_builder_guidance_mentions_no_scoring_or_evaluation(tmp_path: Path) -> None:
    context = GuidanceContext(project_dir=tmp_path, operation="optimize")

    text = make_plugin().guidance("builder", context)

    assert "workflow.json" in text
    assert EVALUATION_WORDS.search(text) is None
