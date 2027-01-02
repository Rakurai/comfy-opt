"""Bounded, read-only inspection of authorized originals."""

from __future__ import annotations

import asyncio
import io
import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from loam.adapter import MediaFacts, MediaFrame, MediaFrameError
from PIL import Image

if TYPE_CHECKING:
    from av import VideoFrame

_CAPACITY = threading.BoundedSemaphore(2)
_MAX_BYTES = 64 * 1024 * 1024
# Muxers quantize timestamps to about a millisecond or one stream tick, so steps of 1,008
# and 992 ticks around 1,000 are one constant rate. The frame-relative ceiling keeps the
# allowance small at high rates. Whole frames, drift and variable rates are far larger.
_QUANTUM = 0.001
_CEILING = 0.05


class InvalidMovie(ValueError):
    """The original lacks a usable frame or timing."""


class InspectionCancelled(Exception):
    """The caller stopped this inspection."""


class DecodeLimit(Exception):
    """The original or group exceeds the allowed work."""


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
            raise DecodeLimit("Movie group exceeds its decode budget.")


def decoder() -> None:
    """Require a local H.264 decoder, even when no movie input is bound."""
    try:
        import av

        try:
            av.Codec("h264", "r")
        except (av.codec.codec.UnknownCodecError, av.error.FFmpegError) as exc:
            raise ImportError from exc
    except (ImportError, OSError) as exc:
        raise ImportError(
            "PyAV with H.264 decoding is unavailable. Install comfy-opt[video]."
        ) from exc


def _sample(frame: VideoFrame, origin: int, base: float, time_base: str) -> MediaFrame:
    if frame.pts is None:
        raise InvalidMovie("Missing presentation timestamp.")
    image = frame.to_image()
    image.thumbnail((1024, 1024))
    data = io.BytesIO()
    image.save(data, "JPEG", quality=85)
    return MediaFrame(
        data.getvalue(), "image/jpeg", (frame.pts - origin) * base, frame.pts, time_base
    )


def _interrupted(facts: MediaFacts, exc: DecodeLimit | InspectionCancelled | OSError) -> MediaFacts:
    if isinstance(exc, DecodeLimit):
        return replace(facts, issue="limit", reason=str(exc))
    if isinstance(exc, InspectionCancelled):
        return replace(facts, issue="cancelled", reason="Inspection cancelled.")
    return replace(facts, issue="unavailable", reason="Original unavailable.")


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
        if cancel.is_set() or (stop and stop.is_set()):
            raise InspectionCancelled
        if time.monotonic() >= deadline:
            raise DecodeLimit("Movie inspection exceeded its budget.")

    try:
        check()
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
                raise DecodeLimit("Movie exceeds 64 MiB.")
            if header[8:12] == b"qt  ":
                return replace(facts, issue="unsupported", reason="Unsupported container.")
            return _movie(source, requested, full, budget, check)
    except (DecodeLimit, InspectionCancelled, OSError) as exc:
        return _interrupted(facts, exc)


def _movie(
    source: io.BufferedReader,
    requested: float | None,
    full: bool,
    budget: DecodeBudget,
    check: Callable[[], None],
) -> MediaFacts | MediaFrame:
    facts = MediaFacts("video", "video/mp4")
    try:
        decoder()
        import av
    except ImportError as exc:
        return replace(facts, issue="decoder", reason=str(exc))
    source.seek(0)
    try:
        with av.open(source, mode="r", format="mov", options={"enable_drefs": "0"}) as container:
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
            if not stream.time_base:
                raise InvalidMovie("Missing movie time base.")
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
                raise InvalidMovie("Missing movie timing or dimensions.")
            if (
                max(width, height) > 1920
                or min(width, height) > 1080
                or rate > 30
                or duration > 30
                or stream.frames > 900
            ):
                raise DecodeLimit("Movie exceeds 30 seconds, 1080p or 30 fps.")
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
                    return replace(
                        facts,
                        issue="unsupported",
                        reason="Requested time is outside the clip.",
                    )
                container.seek(origin + math.floor(requested / base), stream=stream, backward=True)
            stream.codec_context.options = {"err_detect": "explode"}
            stream.codec_context.thread_count = 1
            previous = None
            previous_time = -math.inf
            stamps: list[float] = []
            count = 0
            check()
            for frame in container.decode(stream):
                budget.charge(pixels=frame.width * frame.height)
                check()
                count += 1
                if count > 900 or (frame.width, frame.height) != (width, height):
                    raise DecodeLimit("Movie exceeds the frame or pixel budget.")
                if frame.is_corrupt or frame.pts is None:
                    raise InvalidMovie("Corrupt frame or invalid timestamp.")
                actual = (frame.pts - origin) * base
                if actual <= previous_time:
                    raise InvalidMovie("Non-increasing timestamp.")
                if requested is not None and actual > requested + 1e-9:
                    if previous is None:
                        raise InvalidMovie("Cannot identify the requested frame.")
                    return _sample(previous, origin, base, str(stream.time_base))
                stamps.append(actual)
                previous_time = actual
                previous = frame
            if previous is None:
                raise InvalidMovie("Incomplete movie or inconsistent duration.")
            period = 1 / rate
            if full and len(stamps) > 1:
                period = (stamps[-1] - stamps[0]) / (len(stamps) - 1)
            quantum = max(_QUANTUM, base)
            tolerance = min(_CEILING * period, quantum) + 1e-6
            # The stream duration also rounds the last packet, so the end gets two quanta.
            end_tolerance = min(_CEILING * period, 2 * quantum) + 1e-6
            if full and (
                abs(stamps[0]) > tolerance
                or any(abs(t - stamps[0] - i * period) > tolerance for i, t in enumerate(stamps))
            ):
                return replace(facts, issue="unsupported", reason="Expected constant frame rate.")
            if abs(previous_time + period - duration) > end_tolerance:
                raise InvalidMovie("Incomplete movie or inconsistent duration.")
            if requested is not None:
                return _sample(previous, origin, base, str(stream.time_base))
            if stream.frames and count != stream.frames:
                raise InvalidMovie("Incomplete movie.")
            return replace(facts, frame_count=count)
    except (av.error.InvalidDataError, av.error.EOFError, InvalidMovie):
        return replace(facts, issue="corrupt", reason="Movie unreadable or incomplete.")
    except av.error.FFmpegError:
        return replace(facts, issue="decoder", reason="The decoder could not process the movie.")
    except (DecodeLimit, InspectionCancelled, OSError) as exc:
        return _interrupted(facts, exc)


async def _inspect(
    path: Path,
    requested: float | None = None,
    full: bool = False,
    stop: asyncio.Event | None = None,
    budget: DecodeBudget | None = None,
) -> MediaFacts | MediaFrame:
    cancel = threading.Event()

    def run() -> MediaFacts | MediaFrame:
        deadline = time.monotonic() + 2
        while True:
            if cancel.is_set() or (stop and stop.is_set()):
                return MediaFacts(
                    "unknown",
                    "application/octet-stream",
                    issue="cancelled",
                    reason="Inspection cancelled.",
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return MediaFacts(
                    "unknown", "application/octet-stream", issue="busy", reason="Decoder busy."
                )
            if _CAPACITY.acquire(timeout=min(remaining, 0.05)):
                break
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
    if isinstance(time_seconds, bool) or not math.isfinite(time_seconds) or time_seconds < 0:
        raise MediaFrameError("unsupported", "Expected a finite non-negative clip time.")
    result = await _inspect(path, time_seconds)
    if isinstance(result, MediaFacts):
        raise MediaFrameError(result.issue or "unsupported", result.reason or "Expected a movie.")
    return result
