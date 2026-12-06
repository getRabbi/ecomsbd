"""In-memory platform doubles for tests and local runs (ADR 0010: tests never
touch the network). One class serves every platform code."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

from app.core.clock import utc_now
from app.social.port import (
    ChannelStats,
    Connection,
    ContentNotFoundError,
    ContentRef,
    StatsReading,
    UnsupportedUrlError,
    get_manifest,
)

__all__ = ["FakePlatform", "FakeVideo"]


@dataclass(slots=True)
class FakeVideo:
    channel_id: str
    views: int = 0
    likes: int = 0
    comments: int = 0
    title: str = "Test video"
    description: str = ""
    available: bool = True
    kind: str = "video"
    published_at: datetime | None = None


@dataclass(slots=True)
class FakePlatform:
    code: str
    videos: dict[str, FakeVideo] = field(default_factory=dict)
    channels: dict[str, ChannelStats] = field(default_factory=dict)
    #: Every call, for budget and batching assertions.
    calls: list[tuple[str, int]] = field(default_factory=list)

    @property
    def manifest(self):  # type: ignore[no-untyped-def]
        return get_manifest(self.code)

    def add_channel(self, channel_id: str, **kw: object) -> ChannelStats:
        stats = ChannelStats(platform=self.code, channel_id=channel_id, **kw)  # type: ignore[arg-type]
        self.channels[channel_id] = stats
        return stats

    def add_video(self, video_id: str, channel_id: str, **kw: object) -> FakeVideo:
        video = FakeVideo(channel_id=channel_id, **kw)  # type: ignore[arg-type]
        self.videos[video_id] = video
        return video

    def _id(self, url: str) -> tuple[str, str]:
        if self.code == "youtube":
            from app.social.youtube import parse_url

            return parse_url(url)
        tail = [p for p in url.split("?")[0].split("/") if p]
        if not tail:
            raise UnsupportedUrlError("empty link")
        return ("channel" if tail[-1] in self.channels else "video"), tail[-1]

    async def resolve(self, url: str) -> ContentRef:
        self.calls.append(("resolve", 1))
        kind, ident = self._id(url)
        if kind in ("channel", "handle", "user"):
            for cid, stats in self.channels.items():
                if ident in (cid, stats.handle):
                    return ContentRef(self.code, cid, "channel", url, cid)
            raise ContentNotFoundError("no such channel")
        video = self.videos.get(ident)
        if video is None or not video.available:
            raise ContentNotFoundError("no such video")
        return ContentRef(
            self.code, ident, video.kind if kind == "video" else kind, url, video.channel_id
        )

    async def read_stats(
        self, refs: list[ContentRef], *, purpose: str = "snapshots"
    ) -> list[StatsReading]:
        size = self.manifest.batch_size
        now = utc_now()
        out = []
        for start in range(0, len(refs), size):
            batch = refs[start : start + size]
            self.calls.append(("read_stats", len(batch)))
            for ref in batch:
                video = self.videos.get(ref.content_id)
                if video is None or not video.available:
                    out.append(StatsReading(ref=ref, read_at=now, available=False))
                    continue
                raw = f"{video.views}:{video.likes}:{video.comments}"
                out.append(
                    StatsReading(
                        ref=ref,
                        read_at=now,
                        available=True,
                        views=video.views,
                        likes=video.likes,
                        comments=video.comments,
                        channel_id=video.channel_id,
                        title=video.title,
                        published_at=video.published_at,
                        privacy="public",
                        description=video.description,
                        raw_hash=hashlib.sha256(raw.encode()).hexdigest(),
                    )
                )
        return out

    async def channel_profile(self, conn: Connection | None, channel_id: str) -> ChannelStats:
        self.calls.append(("channel_profile", 1))
        for cid, stats in self.channels.items():
            if channel_id in (cid, stats.handle):
                return stats
        raise ContentNotFoundError("no such channel")

    async def recent_items(
        self, conn: Connection | None, channel_id: str, limit: int
    ) -> list[ContentRef]:
        self.calls.append(("recent_items", 1))
        return [
            ContentRef(self.code, vid, v.kind, f"fake://{self.code}/{vid}", channel_id)
            for vid, v in self.videos.items()
            if v.channel_id == channel_id
        ][:limit]
