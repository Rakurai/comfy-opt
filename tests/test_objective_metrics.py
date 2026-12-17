"""E7: the five objective metrics of one decoded image.

Expected values are worked by hand from the definitions in `docs/model.md` (luminance scaled to
[0, 1], the 4-neighbour Laplacian over pixels with all four neighbours, population statistics,
clipping at exactly 0 and 255), never read back from the implementation.
"""

from __future__ import annotations

import pytest
from PIL import Image

# Red until the objective-metrics task adds the module; that task removes this ignore.
from comfy_opt.core import objective_metrics  # type: ignore[attr-defined]

TOLERANCE = 1e-9


def flat(value: int, size: tuple[int, int] = (6, 4)) -> Image.Image:
    return Image.new("L", size, value)


def with_white_pixel(at: tuple[int, int], size: tuple[int, int] = (5, 5)) -> Image.Image:
    image = Image.new("L", size, 0)
    image.putpixel(at, 255)
    return image


def as_dict(image: Image.Image) -> dict[str, float]:
    metrics: dict[str, float] = objective_metrics.measure(image).model_dump()
    return metrics


def test_a_flat_black_image_has_no_sharpness_and_is_entirely_dark_clipped() -> None:
    assert as_dict(flat(0)) == pytest.approx(
        {
            "sharpness": 0.0,
            "luminance_mean": 0.0,
            "luminance_std": 0.0,
            "clipped_dark": 1.0,
            "clipped_bright": 0.0,
        },
        abs=TOLERANCE,
    )


def test_a_flat_white_image_is_entirely_bright_clipped() -> None:
    assert as_dict(flat(255)) == pytest.approx(
        {
            "sharpness": 0.0,
            "luminance_mean": 1.0,
            "luminance_std": 0.0,
            "clipped_dark": 0.0,
            "clipped_bright": 1.0,
        },
        abs=TOLERANCE,
    )


def test_a_flat_mid_grey_image_clips_nothing_and_reads_its_luminance() -> None:
    assert as_dict(flat(51)) == pytest.approx(
        {
            "sharpness": 0.0,
            "luminance_mean": 0.2,
            "luminance_std": 0.0,
            "clipped_dark": 0.0,
            "clipped_bright": 0.0,
        },
        abs=TOLERANCE,
    )


def test_one_white_pixel_on_black_gives_the_hand_worked_laplacian_variance() -> None:
    # Interior pixels of a 5x5 image are the 3x3 block around the centre. The Laplacian there is
    # -4 at the white centre, +1 at its four neighbours and 0 at the corners: mean 0, population
    # variance (16 + 4 * 1) / 9. A Laplacian clipped at zero, as an 8-bit filter would give,
    # reads (4 / 9) - (4 / 9) ** 2 instead.
    metrics = as_dict(with_white_pixel((2, 2)))

    assert metrics["sharpness"] == pytest.approx(20 / 9, abs=TOLERANCE)
    assert metrics["luminance_mean"] == pytest.approx(1 / 25, abs=TOLERANCE)
    assert metrics["luminance_std"] == pytest.approx((1 / 25 - (1 / 25) ** 2) ** 0.5, abs=1e-9)
    assert metrics["clipped_dark"] == pytest.approx(24 / 25, abs=TOLERANCE)
    assert metrics["clipped_bright"] == pytest.approx(1 / 25, abs=TOLERANCE)


def test_border_pixels_count_only_as_neighbours_and_no_padding_is_assumed() -> None:
    # A white pixel in the middle of the top edge has no Laplacian of its own. It adds +1 to the
    # one interior pixel below it; the other eight interior values are 0: variance 1/9 - 1/81.
    metrics = as_dict(with_white_pixel((2, 0)))

    assert metrics["sharpness"] == pytest.approx(8 / 81, abs=TOLERANCE)


def test_an_image_too_small_to_have_an_interior_pixel_has_zero_sharpness() -> None:
    image = Image.new("L", (2, 7), 0)
    image.putpixel((0, 3), 255)

    assert as_dict(image)["sharpness"] == 0.0


def test_colour_is_measured_by_its_luma_not_by_a_channel_average() -> None:
    # ITU-R 601-2 luma of pure red is 0.299 * 255, about 76; a channel average would be 85.
    red = Image.new("RGB", (4, 4), (255, 0, 0))

    metrics = as_dict(red)

    assert metrics["luminance_mean"] == pytest.approx(0.299, abs=1 / 255)
    assert (metrics["clipped_dark"], metrics["clipped_bright"]) == (0.0, 0.0)


def test_measuring_the_same_image_twice_gives_the_same_numbers() -> None:
    image = with_white_pixel((1, 3), size=(7, 6))

    assert objective_metrics.measure(image) == objective_metrics.measure(image)


def test_the_metrics_version_names_this_definition() -> None:
    assert objective_metrics.METRICS_VERSION == "metrics-1"
