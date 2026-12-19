"""E7: the five objective metrics of one decoded image.

Expected values are worked by hand from the definitions in `docs/model.md` (luminance scaled to
[0, 1], the 4-neighbour Laplacian over pixels with all four neighbours, population statistics,
clipping at exactly 0 and 255), never read back from the implementation.
"""

from __future__ import annotations

import pytest
from PIL import Image

from comfy_opt.core import objective_metrics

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
