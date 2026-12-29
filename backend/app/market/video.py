"""One optional video per listing: MP4 (H.264), up to 60 seconds and 30 MB. A creator's
intro video (:mod:`app.creator_profiles.intro`) uses the same checks with its own limits.

The browser sends the file straight to object storage with a presigned PUT, so it never
passes through the API. It lands under ``market-uploads/``; confirming reads its header
there (ranged reads, never the whole file) and copies it to the listing. The copy matters:
the upload link still works for a while, and what is shown must be what was checked.
Uploads nobody confirmed are deleted after a day.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from typing import Any

from app.core.clock import utc_now
from app.core.config import Settings, get_settings
from app.core.errors import ValidationError

__all__ = [
    "MAX_VIDEO_BYTES",
    "MAX_VIDEO_SECONDS",
    "UPLOADS",
    "VIDEO_TYPE",
    "check_size",
    "delete_files",
    "market_video_cleanup",
    "mp4_seconds",
    "upload_key",
    "video_invalid",
    "video_key",
    "video_url",
]

log = logging.getLogger(__name__)

MAX_VIDEO_BYTES = 30_000_000
MAX_VIDEO_SECONDS = 60
VIDEO_TYPE = "video/mp4"
UPLOADS = "market-uploads/"
UPLOAD_LINK_SECONDS = 900
UNCONFIRMED_FOR = timedelta(hours=24)
#: The index of a one-minute video is far below this.
_MAX_INDEX = 4_000_000

_MESSAGES = {
    "size": ("The video is larger than {limit} MB", "ভিডিওটি {limit} MB-এর বেশি"),
    "length": ("The video is longer than {limit} seconds", "ভিডিওটি {limit} সেকেন্ডের বেশি"),
    "type": (
        "This video does not play on every phone. Save it as MP4 (H.264) and try again",
        "এই ভিডিও সব ফোনে চলে না। MP4 (H.264) করে আবার দিন",
    ),
    "missing": (
        "The upload did not finish. Add the video again",
        "আপলোড শেষ হয়নি। ভিডিওটি আবার দিন",
    ),
    "photo_first": ("Add a photo first", "আগে একটি ছবি দিন"),
    # The web and the app take this data out before they send the file.
    "metadata": (
        "This video holds hidden data, such as where it was filmed. "
        "Reload the page or update the app, then add it again",
        "ভিডিওটিতে লুকানো তথ্য আছে, যেমন কোথায় তোলা। পেজ রিলোড করে বা অ্যাপ আপডেট করে আবার দিন",
    ),
}
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def video_invalid(reason: str, *, limit: int | None = None) -> ValidationError:
    """``limit``: the number a ``size`` (MB) or ``length`` (seconds) message names."""
    message, message_bn = _MESSAGES[reason]
    number = "" if limit is None else str(limit)
    return ValidationError(
        message.format(limit=number),
        details={"field": "video", "reason": reason},
        message_bn=message_bn.format(limit=number.translate(_BN_DIGITS)),
    )


def upload_key(tenant_id: uuid.UUID, listing_id: uuid.UUID, upload_id: uuid.UUID) -> str:
    return f"{UPLOADS}{tenant_id}/{listing_id}/{upload_id.hex}.mp4"


def video_key(tenant_id: uuid.UUID, listing_id: uuid.UUID, upload_id: uuid.UUID) -> str:
    return f"market/{tenant_id}/{listing_id}/{upload_id.hex}.mp4"


def check_size(size: int, *, max_bytes: int = MAX_VIDEO_BYTES) -> None:
    if size > max_bytes:
        raise video_invalid("size", limit=max_bytes // 1_000_000)
    if size < 1:
        raise video_invalid("missing")


async def video_url(settings: Settings, key: str | None) -> str | None:
    from app.market.images import image_urls

    return next(iter(await image_urls(settings, [key] if key else [])), None)


# ------------------------------------------------------------- the file ---


def _boxes(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """The ``(type, content)`` boxes of an MP4 container; stops at a broken one."""
    at = 0
    while at + 8 <= len(data):
        size, head = int.from_bytes(data[at : at + 4]), 8
        kind = data[at + 4 : at + 8]
        if size == 1:
            size, head = int.from_bytes(data[at + 8 : at + 16]), 16
        elif size == 0:
            size = len(data) - at
        if size < head or at + size > len(data):
            return
        yield kind, data[at + head : at + size]
        at += size


def _child(data: bytes, *path: bytes) -> bytes | None:
    for kind in path:
        found = next((content for k, content in _boxes(data) if k == kind), None)
        if found is None:
            return None
        data = found
    return data


def _seconds(header: bytes | None) -> float:
    """The length in an ``mvhd`` or ``mdhd`` box (version 0 or 1)."""
    if not header:
        return 0.0
    if header[0] == 1:
        scale, length = header[20:24], header[24:32]
    else:
        scale, length = header[12:16], header[16:20]
    units = int.from_bytes(scale)
    return int.from_bytes(length) / units if units else 0.0


def _read_index(moov: bytes) -> float:
    """The length of an H.264 video from its index (``moov``)."""
    if _child(moov, b"mvex") is not None:
        raise video_invalid("type")  # fragmented: the index does not hold the real length
    lengths = [_seconds(_child(moov, b"mvhd"))]
    pictures = 0
    for kind, track in _boxes(moov):
        media = _child(track, b"mdia") if kind == b"trak" else None
        if media is None:
            continue
        lengths.append(_seconds(_child(media, b"mdhd")))
        if (_child(media, b"hdlr") or b"")[8:12] != b"vide":
            continue
        samples = _child(media, b"minf", b"stbl", b"stsd") or b""
        # stsd: version and count (8 bytes), then the entries: size, codec.
        if samples[12:16] not in (b"avc1", b"avc3"):
            raise video_invalid("type")
        pictures += 1
    if not pictures or max(lengths) <= 0:
        raise video_invalid("type")
    return max(lengths)


def _has_metadata(moov: bytes) -> bool:
    """Whether the index still has a ``udta`` or ``meta`` box, for the film or for one of
    its tracks: a phone writes the place where it was filmed there."""
    holders = [moov, *(content for kind, content in _boxes(moov) if kind == b"trak")]
    return any(kind in (b"udta", b"meta") for box in holders for kind, _content in _boxes(box))


async def mp4_seconds(
    read: Callable[[int, int], Awaitable[bytes]],
    size: int,
    *,
    max_seconds: int = MAX_VIDEO_SECONDS,
    refuse_metadata: bool = False,
) -> float:
    """The length of the MP4 behind ``read(start, length)``; refuses anything that is not
    an MP4 with H.264 pictures, or that runs longer than ``max_seconds``."""
    at = 0
    for _ in range(32):
        if at + 8 > size:
            break
        head = await read(at, min(16, size - at))
        length, kind = int.from_bytes(head[:4]), head[4:8]
        if at == 0 and (kind != b"ftyp" or head[8:12] == b"qt  "):
            break
        if length == 1:
            length = int.from_bytes(head[8:16])
        elif length == 0:
            length = size - at
        if length < 8 or at + length > size:
            break
        if kind == b"moov":
            if length > _MAX_INDEX:
                break
            content = next((c for _, c in _boxes(await read(at, length))), b"")
            seconds = _read_index(content)
            # Encoders end a "60 second" video a few frames late.
            if seconds > max_seconds + 0.5:
                raise video_invalid("length", limit=max_seconds)
            if refuse_metadata and _has_metadata(content):
                raise video_invalid("metadata")
            return seconds
        at += length
    raise video_invalid("type")


# -------------------------------------------------------------- cleaning ---


async def delete_files(settings: Settings, keys: list[str]) -> set[str]:
    """Files nothing uses any more. A file that stays costs storage only, so a refusal is
    logged and never stops the change it came with. Returns the keys that stayed."""
    if not keys or not settings.r2_configured:
        return set()
    from app.common.object_storage import ObjectStorage

    storage = ObjectStorage(settings)
    stayed: set[str] = set()
    for key in keys:
        try:
            await storage.delete(key)
        except RuntimeError:
            stayed.add(key)
            log.warning("a market file could not be deleted", extra={"object_key": key})
    return stayed


async def market_video_cleanup(ctx: dict[str, Any] | None = None) -> dict[str, int]:
    """Nightly: uploads nobody confirmed within a day."""
    settings = get_settings()
    if not settings.r2_configured:
        return {"deleted": 0}
    from app.common.object_storage import ObjectStorage

    stale = await ObjectStorage(settings).keys_before(UPLOADS, utc_now() - UNCONFIRMED_FOR)
    await delete_files(settings, stale)
    log.info("unconfirmed listing videos deleted", extra={"deleted": len(stale)})
    return {"deleted": len(stale)}
