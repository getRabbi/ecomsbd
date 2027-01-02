"""V6 WP-H1.1: YouTube public adapter, manifests, quota bucket (ADR 0010).

The adapter runs against ``httpx.MockTransport`` with payloads shaped like the
Data API v3 answers: no network, the key never in an error.
"""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.social.port import (
    ContentNotFoundError,
    ContentRef,
    PlatformUnavailableError,
    QuotaExhaustedError,
    UnsupportedUrlError,
    manifests,
)
from app.social.quota import QuotaBucket, usage
from app.social.registry import cpm_supported
from app.social.youtube import YouTubePublic, batches, parse_url

VID = "dQw4w9WgXcQ"
CHAN = "UC" + "a" * 22
#: Not ``UU`` + the channel's id: the id comes from ``channels.list``, never from a guess.
UPLOADS = "UUnamed-by-youtube-00001"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"https://www.youtube.com/watch?v={VID}", ("video", VID)),
        (f"youtube.com/watch?v={VID}&t=42s", ("video", VID)),
        (f"https://m.youtube.com/watch?feature=share&v={VID}", ("video", VID)),
        (f"https://music.youtube.com/watch?v={VID}", ("video", VID)),
        (f"https://youtu.be/{VID}?si=abc", ("video", VID)),
        (f"https://www.youtube.com/shorts/{VID}", ("short", VID)),
        (f"https://youtube.com/shorts/{VID}?feature=share", ("short", VID)),
        (f"https://www.youtube.com/live/{VID}", ("live", VID)),
        (f"https://www.youtube.com/embed/{VID}", ("video", VID)),
        (f"https://www.youtube.com/channel/{CHAN}", ("channel", CHAN)),
        ("https://www.youtube.com/@RimaStyles", ("handle", "@RimaStyles")),
        ("https://www.youtube.com/@rima.styles/videos", ("handle", "@rima.styles")),
        ("https://www.youtube.com/user/rimastyles", ("user", "rimastyles")),
    ],
)
def test_parse_url(url: str, expected: tuple[str, str]) -> None:
    assert parse_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://vimeo.com/123",
        "https://youtu.be/short",
        "https://www.youtube.com/watch?v=tooShort",
        "https://www.youtube.com/c/legacyname",
        "https://www.youtube.com/",
        "https://www.facebook.com/watch?v=" + VID,
        "javascript:alert(1)",
        f"javascript://www.youtube.com/watch?v={VID}",
        f"https://www.youtube.com/watch?v={VID}%0A",
        "https://[bad",
    ],
)
def test_parse_url_refuses(url: str) -> None:
    with pytest.raises(UnsupportedUrlError):
        parse_url(url)


def test_manifests_declare_capabilities() -> None:
    found = manifests()
    assert set(found) == {"youtube", "facebook_page", "instagram", "tiktok"}
    yt = found["youtube"]
    assert yt.verified_views and not yt.needs_connection and yt.batch_size == 50
    assert yt.cost("videos.list") == 1 and yt.level == "L1"
    for code in ("facebook_page", "instagram", "tiktok"):
        # Unverified until app review: unsupported, never CPM (spec H3, ADR 0010).
        assert not found[code].verified_views and found[code].needs_connection
        assert not cpm_supported(found[code], connection_live=True)
    assert cpm_supported(yt, connection_live=False)
    assert found["facebook_page"].blocked_code == "META_APP_REVIEW_REQUIRED"
    assert found["tiktok"].blocked_code == "TIKTOK_APP_APPROVAL_REQUIRED"


def _settings(**kw: object) -> Settings:
    base = Settings(_env_file=None)  # type: ignore[call-arg]
    return base.model_copy(update={"youtube_api_key": SecretStr("test-key-123"), **kw})


def _video(vid: str, views: int, privacy: str = "public") -> dict[str, object]:
    return {
        "id": vid,
        "snippet": {
            "channelId": CHAN,
            "title": f"Video {vid}",
            "description": "Promo ECOMSBD-ABC234",
            "publishedAt": "2026-12-01T10:00:00Z",
        },
        "statistics": {"viewCount": str(views), "likeCount": "10", "commentCount": "2"},
        "status": {"privacyStatus": privacy},
    }


class Recorder:
    def __init__(self, status: int = 200, body: object | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.status = status
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.body is not None:
            return httpx.Response(self.status, json=self.body)
        path = request.url.path
        params = request.url.params
        if path.endswith("/videos"):
            ids = params["id"].split(",")
            items = [_video(i, 1000 + n) for n, i in enumerate(ids) if not i.startswith("gone")]
            return httpx.Response(200, json={"items": items})
        if path.endswith("/channels"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": CHAN,
                            "snippet": {
                                "title": "Rima Styles",
                                "customUrl": "@rimastyles",
                                "description": "Shop with me",
                                "thumbnails": {"default": {"url": "https://i/x.jpg"}},
                            },
                            "statistics": {
                                "subscriberCount": "12000",
                                "videoCount": "80",
                                "viewCount": "990000",
                                "hiddenSubscriberCount": False,
                            },
                            "contentDetails": {"relatedPlaylists": {"uploads": UPLOADS}},
                        }
                    ]
                },
            )
        if path.endswith("/playlistItems"):
            assert params["playlistId"] == UPLOADS
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"contentDetails": {"videoId": "abcdefghij" + str(i)}} for i in range(3)
                    ]
                },
            )
        return httpx.Response(404, json={})


def _adapter(recorder: Recorder, **kw: object) -> YouTubePublic:
    http = httpx.AsyncClient(transport=httpx.MockTransport(recorder))
    return YouTubePublic(_settings(**kw), http=http)


async def test_stats_are_batched_fifty_ids_per_unit() -> None:
    rec = Recorder()
    yt = _adapter(rec)
    refs = [ContentRef("youtube", f"vid{n:08d}", "video", "u") for n in range(120)]
    refs.append(ContentRef("youtube", "gone0000000", "video", "u"))
    readings = await yt.read_stats(refs)
    assert len(rec.requests) == 3  # 50 + 50 + 21
    assert all(len(r.url.params["id"].split(",")) <= 50 for r in rec.requests)
    assert readings[0].views == 1000 and readings[0].channel_id == CHAN and readings[0].available
    assert readings[-1].available is False and readings[-1].views is None
    assert readings[0].raw_hash and len(readings[0].raw_hash) == 64
    used = await usage("youtube", _settings())
    assert used["purposes"]["snapshots"]["used"] == 3


async def test_private_video_is_not_available() -> None:
    rec = Recorder(body={"items": [_video(VID, 50, privacy="private")]})
    reading = (await _adapter(rec).read_stats([ContentRef("youtube", VID, "video", "u")]))[0]
    assert reading.available is False


async def test_resolve_channel_profile_and_recent_items() -> None:
    yt = _adapter(Recorder())
    ref = await yt.resolve(f"https://youtu.be/{VID}")
    assert (ref.kind, ref.channel_id) == ("video", CHAN)
    chan = await yt.resolve("https://www.youtube.com/@rimastyles")
    assert (chan.kind, chan.content_id) == ("channel", CHAN)
    stats = await yt.channel_profile(None, CHAN)
    assert (stats.followers, stats.video_count, stats.handle) == (12000, 80, "@rimastyles")
    recent = await yt.recent_items(None, CHAN, 2)
    assert [r.content_id for r in recent] == ["abcdefghij0", "abcdefghij1"]


def _channel_answers(
    videos: str, playlist: httpx.Response, uploads: str | None = UPLOADS
) -> tuple[YouTubePublic, list[str]]:
    """The adapter on a channel with ``videos`` public videos; the paths it asked for."""
    asked: list[str] = []
    item = {
        "id": CHAN,
        "statistics": {"subscriberCount": "1", "videoCount": videos},
        "contentDetails": {"relatedPlaylists": {"uploads": uploads} if uploads else {}},
    }

    def route(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[-1])
        if asked[-1] == "channels":
            assert "contentDetails" in request.url.params["part"].split(",")
            return httpx.Response(200, json={"items": [item]})
        return playlist

    http = httpx.AsyncClient(transport=httpx.MockTransport(route))
    return YouTubePublic(_settings(), http=http), asked


def _refused(status: int, reason: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": status, "errors": [{"reason": reason}]}})


async def test_the_uploads_playlist_is_the_one_the_channel_names() -> None:
    rec = Recorder()
    yt = _adapter(rec)
    await yt.channel_profile(None, CHAN)
    assert len(await yt.recent_items(None, CHAN, 5)) == 3
    paths = [r.url.path.rsplit("/", 1)[-1] for r in rec.requests]
    assert paths == ["channels", "playlistItems"]  # the channel is not read twice
    # Asked for alone, or again: the channel is read first, so nothing old is used.
    assert len(await yt.recent_items(None, CHAN, 5)) == 3
    assert [r.url.path.rsplit("/", 1)[-1] for r in rec.requests[2:]] == paths


async def test_a_channel_without_videos_has_no_items_and_no_error() -> None:
    # Live, 2027-01-01: the uploads playlist of an empty channel answers 404.
    yt, asked = _channel_answers("0", _refused(404, "playlistNotFound"))
    stats = await yt.channel_profile(None, CHAN)
    assert (stats.followers, stats.video_count) == (1, 0)
    assert await yt.recent_items(None, CHAN, 12) == []
    assert asked == ["channels"]


@pytest.mark.parametrize(
    ("status", "reason", "error"),
    [
        (404, "playlistNotFound", PlatformUnavailableError),
        (403, "playlistItemsNotAccessible", PlatformUnavailableError),
        (400, "keyInvalid", PlatformUnavailableError),
        (403, "quotaExceeded", QuotaExhaustedError),
    ],
)
async def test_a_refused_playlist_is_an_error_and_is_logged(
    status: int, reason: str, error: type[Exception], caplog: pytest.LogCaptureFixture
) -> None:
    yt, _ = _channel_answers("5", _refused(status, reason))
    with pytest.raises(error):
        await yt.recent_items(None, CHAN, 12)
    [line] = [r for r in caplog.records if r.getMessage() == "youtube: call refused"]
    said = (line.__dict__["resource"], line.__dict__["status"], line.__dict__["reason"])
    assert said == ("playlistItems", status, reason)
    assert "test-key-123" not in str(line.__dict__)


async def test_videos_without_an_uploads_playlist_is_not_read_as_none() -> None:
    yt, asked = _channel_answers("5", _refused(404, "playlistNotFound"), uploads=None)
    with pytest.raises(PlatformUnavailableError) as exc:
        await yt.recent_items(None, CHAN, 12)
    assert exc.value.reason == "BAD_ANSWER" and asked == ["channels"]


async def test_missing_video_and_errors_never_leak_the_key() -> None:
    with pytest.raises(ContentNotFoundError):
        await _adapter(Recorder(body={"items": []})).resolve(f"https://youtu.be/{VID}")
    quota = Recorder(status=403, body={"error": {"errors": [{"reason": "quotaExceeded"}]}})
    with pytest.raises(QuotaExhaustedError) as exc:
        await _adapter(quota).read_stats([ContentRef("youtube", VID, "video", "u")])
    assert "test-key-123" not in str(exc.value)
    down = Recorder(status=503, body={"error": "x"})
    with pytest.raises(PlatformUnavailableError) as failed:
        await _adapter(down).read_stats([ContentRef("youtube", VID, "video", "u")])
    assert failed.value.reason == "HTTP_503" and "test-key-123" not in str(failed.value)
    assert len(down.requests) == 1  # one attempt, no retry storm


def test_no_key_no_adapter() -> None:
    with pytest.raises(PlatformUnavailableError) as exc:
        YouTubePublic(Settings(_env_file=None))  # type: ignore[call-arg]
    assert exc.value.reason == "YOUTUBE_API_KEY_REQUIRED"


async def test_quota_bucket_budgets_and_alert(caplog: pytest.LogCaptureFixture) -> None:
    settings = _settings()
    day = date(2026, 12, 9)
    bucket = QuotaBucket("youtube", settings, today=day)
    assert bucket.budget("snapshots") == 3000 and bucket.budget("portfolio") == 2000
    for _ in range(2099):
        await bucket.take(1, purpose="snapshots")
    assert not [r for r in caplog.records if getattr(r, "alert", None) == "SOCIAL_QUOTA_70"]
    await bucket.take(1, purpose="snapshots")  # 2,100 = 70 % of 3,000
    alerts = [r for r in caplog.records if getattr(r, "alert", None) == "SOCIAL_QUOTA_70"]
    assert len(alerts) == 1
    await bucket.take(899, purpose="snapshots")
    await bucket.take(1, purpose="snapshots")
    with pytest.raises(QuotaExhaustedError):
        await bucket.take(1, purpose="snapshots")
    assert len([r for r in caplog.records if getattr(r, "alert", None) == "SOCIAL_QUOTA_70"]) == 1
    # The platform total caps every purpose together.
    small = QuotaBucket("youtube", _settings(youtube_daily_unit_budget=3010), today=day)
    for _ in range(10):
        await small.take(1, purpose="portfolio")
    with pytest.raises(QuotaExhaustedError):
        await small.take(1, purpose="portfolio")


def test_batches() -> None:
    assert [len(b) for b in batches([str(i) for i in range(101)])] == [50, 50, 1]
    assert json.dumps(batches([])) == "[]"
