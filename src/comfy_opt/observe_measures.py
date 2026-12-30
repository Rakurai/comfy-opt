"""The five image measures of one decoded image, computed with Pillow alone.

Pure: it reads no file and knows nothing of runs or ComfyUI. Luminance is Pillow's `L` scaled to
[0, 1]. A change to any definition here is a new `METRICS_VERSION`.
"""

from __future__ import annotations

from array import array
from math import fsum, isfinite

from PIL import Image, ImageMath, ImageStat

METRICS_VERSION = "metrics-1"

_LEVELS = 255.0
_MIN_SIDE = 3


class NotFinite(ValueError):  # noqa: N818 - a signal carrying the reason, not an error
    """A computed measure is not a finite number."""


def finite(name: str, value: float) -> float:
    """`value` as a float, or `NotFinite` when it is NaN or infinite."""
    if not isfinite(value):
        raise NotFinite(f"the measure {name!r} is not finite ({value})")
    return float(value)


def sharpness(image: Image.Image) -> float:
    """Population variance of the 4-neighbour Laplacian over pixels with all four neighbours.

    0.0 for an image narrower or shorter than three pixels.
    """
    grey = image.convert("L")
    width, height = grey.size
    if width < _MIN_SIDE or height < _MIN_SIDE:
        return 0.0
    # Float mode keeps the sign that an 8-bit filter would clip to zero.
    values = grey.convert("F")
    centre = values.crop((1, 1, width - 1, height - 1))
    up = values.crop((1, 0, width - 1, height - 2))
    down = values.crop((1, 2, width - 1, height))
    left = values.crop((0, 1, width - 2, height - 1))
    right = values.crop((2, 1, width, height - 1))
    laplacian = ImageMath.lambda_eval(
        lambda args: args["up"] + args["down"] + args["left"] + args["right"] - 4 * args["centre"],
        up=up,
        down=down,
        left=left,
        right=right,
        centre=centre,
    )
    cells = array("f", laplacian.tobytes())
    mean = fsum(cells) / len(cells)
    return fsum((cell - mean) ** 2 for cell in cells) / len(cells) / _LEVELS**2


def luminance_mean(image: Image.Image) -> float:
    return ImageStat.Stat(image.convert("L")).mean[0] / _LEVELS


def luminance_spread(image: Image.Image) -> float:
    """Population standard deviation of luminance."""
    return ImageStat.Stat(image.convert("L")).stddev[0] / _LEVELS


def clipped_dark_fraction(image: Image.Image) -> float:
    grey = image.convert("L")
    return grey.histogram()[0] / (grey.width * grey.height)


def clipped_bright_fraction(image: Image.Image) -> float:
    grey = image.convert("L")
    return grey.histogram()[255] / (grey.width * grey.height)
