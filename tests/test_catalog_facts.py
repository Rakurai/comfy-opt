"""The facts an editor needs from the recorded ComfyUI 0.47.0 catalog.

Expected values are read off `fixtures/node_info_pinned.json` by hand: the recorded answer
defines `VAEDecodeTiled` with four value inputs, and `CheckpointLoaderSimple` with three choices.
"""

from __future__ import annotations

from tests.support.recorded import CHECKPOINT_CHOICES, SEED_MAXIMUM, recorded_catalog


def test_a_link_input_carries_its_port_type_and_a_node_its_output_types() -> None:
    nodes = recorded_catalog().nodes

    decoder = {spec.name: spec for spec in nodes["VAEDecode"].inputs}
    assert (decoder["samples"].type, decoder["vae"].type) == ("LATENT", "VAE")
    assert nodes["VAEDecode"].outputs == ("IMAGE",)
    assert nodes["CheckpointLoaderSimple"].outputs == ("MODEL", "CLIP", "VAE")


def test_a_value_input_carries_its_default_and_bounds() -> None:
    tiled = {spec.name: spec for spec in recorded_catalog().nodes["VAEDecodeTiled"].inputs}

    assert (tiled["tile_size"].default, tiled["tile_size"].minimum, tiled["tile_size"].maximum) == (
        512, 64, 4096,
    )
    assert tiled["overlap"].default == 64
    assert tiled["temporal_size"].default == 64
    assert (tiled["temporal_overlap"].default, tiled["temporal_overlap"].minimum) == (8, 4)


def test_a_choice_input_lists_the_installed_resources() -> None:
    (checkpoint,) = recorded_catalog().nodes["CheckpointLoaderSimple"].inputs

    assert checkpoint.choices == CHECKPOINT_CHOICES


def test_an_integer_bound_keeps_the_exact_value_the_server_declared() -> None:
    seed = {spec.name: spec for spec in recorded_catalog().nodes["KSampler"].inputs}["seed"]

    assert seed.maximum == SEED_MAXIMUM
    assert isinstance(seed.maximum, int)
