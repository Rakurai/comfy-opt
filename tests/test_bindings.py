"""R2: the bindings file maps slots to images under `input/` with an operator-supplied purpose."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.core.bindings import (
    IMAGE_LOADER_CLASSES,
    Binding,
    Bindings,
    image_exists,
    load_bindings,
    parse_bindings,
)
from comfy_opt.core.errors import ComfyOptError
from tests.support.checks import place_image, write_bindings, write_yaml

SECRET_PURPOSE = "PURPOSE-SECRET-91bc"


def entry(**changes: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {"slot": "reference", "image": "input/ref.png", "purpose": "Match it"}
    fields.update(changes)
    return fields


def rejected(document: Any) -> ComfyOptError:
    with pytest.raises(ComfyOptError) as raised:
        parse_bindings(document)
    return raised.value


def test_the_image_loaders_are_the_core_nodes_that_read_from_the_input_directory() -> None:
    assert set(IMAGE_LOADER_CLASSES) == {"LoadImage", "LoadImageMask"}


def test_entries_load_in_order_with_slot_image_and_purpose() -> None:
    bindings = parse_bindings(
        {
            "bindings": [
                entry(),
                entry(slot="style", image="input/style/look.jpg", purpose="Borrow the palette"),
            ]
        }
    )

    assert bindings == Bindings(
        entries=(
            Binding(slot="reference", image="input/ref.png", purpose="Match it"),
            Binding(slot="style", image="input/style/look.jpg", purpose="Borrow the palette"),
        )
    )


def test_one_image_may_feed_several_slots() -> None:
    bindings = parse_bindings({"bindings": [entry(), entry(slot="style")]})

    assert [b.image for b in bindings.entries] == ["input/ref.png", "input/ref.png"]


def test_an_empty_list_is_no_bindings() -> None:
    assert parse_bindings({"bindings": []}) == Bindings()


def test_an_absent_file_is_no_bindings(tmp_path: Path) -> None:
    assert load_bindings(tmp_path) == Bindings()


def test_a_file_loads_from_the_target_root(tmp_path: Path) -> None:
    write_bindings(tmp_path, ("reference", "input/ref.png", "Match it"))

    assert load_bindings(tmp_path) == Bindings(
        entries=(Binding(slot="reference", image="input/ref.png", purpose="Match it"),)
    )


@pytest.mark.parametrize(
    ("document", "named"),
    [
        ({"bindings": [entry(), entry(slot="style", purpose="")]}, "#1"),
        ({"bindings": [entry(), entry(), entry(slot="style", image="")]}, "#2"),
        ({"bindings": [entry(slot="")]}, "#0"),
        ({"bindings": [entry(image=3)]}, "#0"),
        ({"bindings": [{"slot": "reference", "image": "input/ref.png"}]}, "#0"),
        ({"bindings": [{"image": "input/ref.png", "purpose": "Match it"}]}, "#0"),
        ({"bindings": [entry(note="an extra field")]}, "#0"),
        ({"bindings": ["reference"]}, "#0"),
    ],
    ids=[
        "empty purpose",
        "empty image",
        "empty slot",
        "image not a string",
        "no purpose",
        "no slot",
        "unknown field",
        "not a mapping",
    ],
)
def test_a_malformed_entry_fails_the_load_naming_it_by_position(
    document: Any, named: str
) -> None:
    error = rejected(document)

    assert error.code == "invalid_bindings"
    assert named in error.message
    assert error.details == {"file": "bindings.yaml"}


@pytest.mark.parametrize(
    "image",
    [
        "ref.png",
        "other/ref.png",
        "input",
        "input/",
        "/input/ref.png",
        "/etc/passwd",
        "input/../ref.png",
        "input/../../outside.png",
        "../input/ref.png",
    ],
)
def test_an_image_path_that_is_not_under_input_fails_the_load(image: str) -> None:
    error = rejected({"bindings": [entry(image=image)]})

    assert error.code == "invalid_bindings"
    assert "#0" in error.message


def test_a_slot_bound_twice_fails_the_load_naming_the_slot() -> None:
    error = rejected({"bindings": [entry(), entry(image="input/other.png")]})

    assert error.code == "invalid_bindings"
    assert "reference" in error.message


@pytest.mark.parametrize(
    "document",
    [[], {}, {"bindings": "input/ref.png"}, {"bindings": {"reference": "input/ref.png"}}],
    ids=["a list", "no bindings key", "bindings a string", "bindings a mapping"],
)
def test_the_file_shape_is_a_mapping_with_a_list_of_bindings(document: Any) -> None:
    error = rejected(document)

    assert error.code == "invalid_bindings"


def test_an_unknown_top_level_key_fails_the_load() -> None:
    error = rejected({"bindings": [], "notes": "x"})

    assert error.code == "invalid_bindings"
    assert "notes" in error.message


@pytest.mark.parametrize(
    "content",
    ["bindings: [unterminated\n", "- not\n- a mapping\n"],
    ids=["not yaml", "not a mapping"],
)
def test_a_file_that_does_not_parse_fails_the_load_without_its_content(
    tmp_path: Path, content: str
) -> None:
    (tmp_path / "bindings.yaml").write_text(content)

    with pytest.raises(ComfyOptError) as raised:
        load_bindings(tmp_path)

    assert raised.value.code == "invalid_bindings"
    assert raised.value.details == {"file": "bindings.yaml"}


def test_a_load_error_never_carries_a_purpose(tmp_path: Path) -> None:
    write_yaml(
        tmp_path / "bindings.yaml",
        {"bindings": [entry(purpose=SECRET_PURPOSE, image="elsewhere/ref.png")]},
    )

    with pytest.raises(ComfyOptError) as raised:
        load_bindings(tmp_path)

    assert SECRET_PURPOSE not in raised.value.message
    assert SECRET_PURPOSE not in str(raised.value.details)


def test_an_image_exists_when_it_is_a_regular_file_under_input(tmp_path: Path) -> None:
    place_image(tmp_path, "input/nested/ref.png")

    assert image_exists(tmp_path, "input/nested/ref.png")
    assert not image_exists(tmp_path, "input/nested/gone.png")


def test_a_directory_is_not_an_image(tmp_path: Path) -> None:
    (tmp_path / "input" / "folder").mkdir(parents=True)

    assert not image_exists(tmp_path, "input/folder")


def test_a_link_that_leaves_the_input_directory_is_missing(tmp_path: Path) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"x")
    target = tmp_path / "experiment"
    (target / "input").mkdir(parents=True)
    os.symlink(outside, target / "input" / "link.png")

    assert not image_exists(target, "input/link.png")


def test_a_link_that_stays_inside_the_input_directory_is_present(tmp_path: Path) -> None:
    place_image(tmp_path, "input/real.png")
    os.symlink(tmp_path / "input" / "real.png", tmp_path / "input" / "alias.png")

    assert image_exists(tmp_path, "input/alias.png")
