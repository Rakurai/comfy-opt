"""R1 and R3 at the pure interface: which inputs are surfaced, and into which file.

The templates and expected surfaces are written out by hand from the stated rules, not
derived by running the code under test.
"""

from __future__ import annotations

from typing import Any

import pytest

from comfy_opt.core.decomposition import decompose
from tests.support.ui import load_fixture


def node(class_type: str, **inputs: Any) -> dict[str, Any]:
    return {"class_type": class_type, "inputs": inputs}


def test_text_to_image_template_decomposes_into_the_four_groups() -> None:
    surfaces = decompose(load_fixture("t2i_api_expected.json"))

    assert surfaces == {
        "prompts.yaml": {
            "6": {"text": "beautiful scenery nature glass bottle landscape"},
            "7": {"text": "text, watermark"},
        },
        "sampler.yaml": {
            "3": {
                "seed": 156680208700286,
                "steps": 20,
                "cfg": 8,
                "sampler_name": "euler",
                "scheduler": "normal",
                "denoise": 1,
            }
        },
        "model.yaml": {"4": {"ckpt_name": "v1-5-pruned-emaonly.safetensors"}},
        "misc.yaml": {
            "5": {"width": 512, "height": 512, "batch_size": 1},
            "9": {"filename_prefix": "ComfyUI"},
        },
    }


def test_a_node_with_only_connection_inputs_has_no_entry() -> None:
    template = {"8": node("VAEDecode", samples=["3", 0], vae=["4", 2])}

    assert decompose(template) == {}


def test_connection_inputs_are_left_out_of_a_node_that_also_has_values() -> None:
    template = {"6": node("CLIPTextEncode", clip=["4", 1], text="a cat")}

    assert decompose(template) == {"prompts.yaml": {"6": {"text": "a cat"}}}


def test_only_a_node_reference_and_slot_index_is_a_connection() -> None:
    template = {
        "1": node(
            "Frobnicate",
            link=["4", 1],
            two_strings=["a", "b"],
            three_items=["4", 1, 2],
            mapping={"k": 1},
            flag=True,
            nothing=None,
            number=0,
        )
    }

    assert decompose(template) == {
        "misc.yaml": {
            "1": {
                "two_strings": ["a", "b"],
                "three_items": ["4", 1, 2],
                "mapping": {"k": 1},
                "flag": True,
                "nothing": None,
                "number": 0,
            }
        }
    }


@pytest.mark.parametrize(
    ("class_type", "file"),
    [
        ("CLIPTextEncode", "prompts.yaml"),
        ("KSampler", "sampler.yaml"),
        ("KSamplerAdvanced", "sampler.yaml"),
        ("CheckpointLoaderSimple", "model.yaml"),
        ("LoraLoader", "model.yaml"),
        ("VAELoader", "model.yaml"),
        ("SaveImage", "misc.yaml"),
        ("EmptyLatentImage", "misc.yaml"),
        ("FrobnicateTheWidgets", "misc.yaml"),
    ],
)
def test_node_type_picks_its_file_and_unrecognized_types_fall_back_to_misc(
    class_type: str, file: str
) -> None:
    template = {"12": node(class_type, value=3)}

    assert decompose(template) == {file: {"12": {"value": 3}}}


def test_each_surfaced_node_lives_in_exactly_one_file_with_its_id_preserved() -> None:
    template = load_fixture("t2i_api_expected.json")

    surfaces = decompose(template)

    placements = [node_id for entries in surfaces.values() for node_id in entries]
    assert len(placements) == len(set(placements))
    assert set(placements) == {"3", "4", "5", "6", "7", "9"}
    assert all(isinstance(node_id, str) for node_id in placements)


def test_an_empty_template_produces_no_files() -> None:
    assert decompose({}) == {}


def test_decomposition_leaves_the_template_unchanged() -> None:
    template = load_fixture("t2i_api_expected.json")
    before = load_fixture("t2i_api_expected.json")

    decompose(template)

    assert template == before
