"""Bounded, read-only inspection of authorized originals."""

import asyncio
import importlib
import io
import math
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from loam.adapter import MediaFacts, MediaFrame
from PIL import Image

_CAPACITY = threading.BoundedSemaphore(2)
_MAX_BYTES = 64 * 1024 * 1024


@dataclass
class DecodeBudget:
    """One sequential group of movie checks, including rejected originals."""

    remaining_bytes: int = 2 * _MAX_BYTES
    remaining_frames: int = 1800
    remaining_pixels: int = 1800 * 1920 * 1080
    deadline: float = field(default_factory=lambda: time.monotonic() + 30)

    def charge(self, *, size: int = 0, pixels: int = 0) -> None:
        self.remaining_bytes -= size
        self.remaining_frames -= int(pixels > 0)
        self.remaining_pixels -= pixels
        if (
            min(self.remaining_bytes, self.remaining_frames, self.remaining_pixels) < 0
            or time.monotonic() > self.deadline
        ):
            raise TimeoutError("Movie group exceeds its decode budget.")


def decoder() -> Any:
    """Require a local H.264 decoder, even when no movie input is bound."""
    try:
        av = importlib.import_module("av")
        av.Codec("h264", "r")
        return av
    except (ImportError, OSError, ValueError) as exc:
        raise ImportError(
            "PyAV with H.264 decoding is unavailable. Install comfy-opt[video]."
        ) from exc


def _sample(frame: Any, origin: int, base: float, time_base: str) -> MediaFrame:
    image = frame.to_image()
    image.thumbnail((1024, 1024))
    data = io.BytesIO()
    image.save(data, "JPEG", quality=85)
    return MediaFrame(
        data.getvalue(), "image/jpeg", (frame.pts - origin) * base, frame.pts, time_base
    )


def _read(
    path: Path,
    requested: float | None,
    full: bool,
    stop: asyncio.Event | None,
    cancel: threading.Event,
    budget: DecodeBudget,
) -> MediaFacts | MediaFrame:
    deadline = time.monotonic() + 15
    facts = MediaFacts("unknown", "application/octet-stream")

    def check() -> None:
        if cancel.is_set() or (stop and stop.is_set()) or time.monotonic() >= deadline:
            raise TimeoutError("Movie inspection stopped or exceeded its budget.")

    try:
        with path.open("rb") as source:
            header = source.read(32)
            mp4 = header[4:8] == b"ftyp" and header[8:12] not in (
                b"avif",
                b"avis",
                b"mif1",
                b"heic",
            )
            if not mp4:
                try:
                    with Image.open(path) as image:
                        return MediaFacts(
                            "image",
                            image.get_format_mimetype() or facts.media_type,
                            image.width,
                            image.height,
                        )
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    return replace(
                        facts, issue="unsupported", reason="Expected an image or an MP4 movie."
                    )
            facts = MediaFacts("video", "video/mp4")
            size = path.stat().st_size
            budget.charge(size=size)
            if size > _MAX_BYTES:
                raise TimeoutError("Movie exceeds 64 MiB.")
            if header[8:12] == b"qt  ":
                return replace(facts, issue="unsupported", reason="Unsupported container.")
            try:
                av = decoder()
            except ImportError as exc:
                return replace(facts, issue="decoder", reason=str(exc))
            source.seek(0)
            with av.open(
                source, mode="r", format="mov", options={"enable_drefs": "0"}
            ) as container:
                streams = [
                    s
                    for s in container.streams.video
                    if not s.disposition & av.stream.Disposition.attached_pic
                ]
                if len(streams) != 1:
                    return replace(
                        facts,
                        kind="unknown",
                        issue="unsupported",
                        reason="Expected one video stream excluding cover art.",
                    )
                stream = streams[0]
                base = float(stream.time_base)
                origin = stream.start_time or 0
                duration = (stream.duration or 0) * base
                rate = float(stream.average_rate or 0)
                width, height = stream.codec_context.width, stream.codec_context.height
                facts = replace(
                    facts,
                    width=width,
                    height=height,
                    duration_seconds=duration,
                    codec=stream.codec_context.name,
                    has_audio=bool(container.streams.audio),
                )
                if facts.codec != "h264":
                    return replace(facts, issue="unsupported", reason="Expected H.264 video.")
                if min(width, height, duration, rate) <= 0:
                    raise ValueError("Missing movie timing or dimensions.")
                if (
                    max(width, height) > 1920
                    or min(width, height) > 1080
                    or rate > 30
                    or duration > 30
                    or stream.frames > 900
                ):
                    raise TimeoutError("Movie exceeds 30 seconds, 1080p or 30 fps.")
                if full and facts.has_audio:
                    return replace(
                        facts,
                        issue="unsupported",
                        reason="Soundtrack preservation is not supported.",
                    )
                if requested is None and not full:
                    return facts
                if requested is not None:
                    if not 0 <= requested < duration:
                        raise ValueError("Requested time is outside the clip.")
                    container.seek(
                        origin + math.floor(requested / base), stream=stream, backward=True
                    )
                stream.codec_context.options = {"err_detect": "explode"}
                stream.codec_context.thread_count = 1
                previous = None
                count = 0
                check()
                for frame in container.decode(stream):
                    budget.charge(pixels=frame.width * frame.height)
                    check()
                    count += 1
                    if count > 900 or (frame.width, frame.height) != (width, height):
                        raise TimeoutError("Movie exceeds the frame or pixel budget.")
                    if (
                        frame.is_corrupt
                        or frame.pts is None
                        or (previous is not None and frame.pts <= previous.pts)
                    ):
                        raise ValueError("Corrupt frame or invalid timestamp.")
                    actual = (frame.pts - origin) * base
                    if requested is not None and actual > requested + 1e-9:
                        if previous is None:
                            raise ValueError("Cannot identify the requested frame.")
                        return _sample(previous, origin, base, str(stream.time_base))
                    if full and abs(actual - (count - 1) / rate) > base + 1e-6:
                        return replace(
                            facts, issue="unsupported", reason="Expected constant frame rate."
                        )
                    previous = frame
                if (
                    previous is None
                    or abs((previous.pts - origin) * base + 1 / rate - duration) > base + 1e-6
                ):
                    raise ValueError("Incomplete movie or inconsistent duration.")
                if requested is not None:
                    return _sample(previous, origin, base, str(stream.time_base))
                if stream.frames and count != stream.frames:
                    raise ValueError("Incomplete movie.")
                return facts
    except TimeoutError as exc:
        return replace(facts, issue="limit", reason=str(exc))
    except (OSError, ValueError, RuntimeError, OverflowError, TypeError) as exc:
        return replace(
            facts, issue="corrupt", reason=f"Movie unreadable or incomplete ({type(exc).__name__})."
        )


async def _inspect(
    path: Path,
    requested: float | None = None,
    full: bool = False,
    stop: asyncio.Event | None = None,
    budget: DecodeBudget | None = None,
) -> MediaFacts | MediaFrame:
    cancel = threading.Event()

    def run() -> MediaFacts | MediaFrame:
        if not _CAPACITY.acquire(timeout=2):
            return MediaFacts(
                "unknown", "application/octet-stream", issue="limit", reason="Decoder busy."
            )
        try:
            return _read(path, requested, full, stop, cancel, budget or DecodeBudget())
        finally:
            _CAPACITY.release()

    try:
        return await asyncio.to_thread(run)
    finally:
        cancel.set()


async def inspect_media(path: Path) -> MediaFacts:
    result = await _inspect(path)
    assert isinstance(result, MediaFacts)
    return result


async def validate_movie(
    path: Path, stop: asyncio.Event, budget: DecodeBudget | None = None
) -> MediaFacts:
    result = await _inspect(path, full=True, stop=stop, budget=budget)
    assert isinstance(result, MediaFacts)
    return result


async def media_frame(path: Path, time_seconds: float) -> MediaFrame:
    if not math.isfinite(time_seconds) or time_seconds < 0:
        raise ValueError("Expected a finite non-negative clip time.")
    result = await _inspect(path, time_seconds)
    if isinstance(result, MediaFacts):
        raise ValueError(result.reason or "Expected a movie.")
    return result
