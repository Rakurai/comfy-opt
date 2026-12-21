"""The five objective metrics of one decoded image (E7), measured with Pillow alone.

Pure: it reads no file and knows nothing of runs or ComfyUI. The definitions live in
`docs/model.md` ("Output checks and evidence"); any change to them is a new `METRICS_VERSION`.
"""

from __future__ import annotations

from array import array
from math import fsum

from PIL import Image, ImageMath, ImageStat

from comfy_opt.core.run_record import ObjectiveMetrics

METRICS_VERSION = "metrics-1"

_LEVELS = 255.0
_MIN_SIDE = 3


def measure(image: Image.Image) -> ObjectiveMetrics:
    """Measure `image` by its Pillow `L` luminance scaled to [0, 1].

    `sharpness` is the population variance of the 4-neighbour Laplacian over the pixels that
    have all four neighbours, 0.0 for an image narrower or shorter than three pixels.
    """
    grey = image.convert("L")
    count = grey.width * grey.height
    stat = ImageStat.Stat(grey)
    histogram = grey.histogram()
    return ObjectiveMetrics(
        sharpness=_sharpness(grey),
        luminance_mean=stat.mean[0] / _LEVELS,
        luminance_std=stat.stddev[0] / _LEVELS,
        clipped_dark=histogram[0] / count,
        clipped_bright=histogram[255] / count,
    )


def _sharpness(grey: Image.Image) -> float:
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
