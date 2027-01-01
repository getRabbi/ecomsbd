"""OAuth for connected platforms (V6 WP-H1.2, ADR 0010).

* YouTube (Google): the login only proves whose channel it is. Google is asked for the
  creator's own channels once (``youtube.readonly``), then the token is revoked and never
  stored. The numbers come from the public API (:mod:`app.social.youtube`).
* Facebook (Facebook Login): authorize → code → short-lived user token → long-lived
  user token (``fb_exchange_token``) → the Pages the creator ticked and may ANALYZE
  (``/me/accounts``; these page tokens do not expire). Scopes: ``pages_show_list``,
  ``pages_read_engagement``, ``read_insights``.
* Instagram (Instagram Login, its own app id and secret): a professional account, no
  Facebook Page needed. The code gives a one-hour token, exchanged for a 60-day one that
  is renewed before it ends. Scopes: ``instagram_business_basic``,
  ``instagram_business_manage_insights``.
  Until Meta's App Review only people with a role on the app can connect either.
* TikTok (Login Kit v2): authorize → code → a short access token and a refresh token
  that is replaced at every refresh (the lifetimes are the ones TikTok answers with,
  never assumed). Four scopes: ``user.info.basic``, ``user.info.profile``,
  ``user.info.stats``, ``video.list``; the creator may refuse any but the first, so what
  is read follows what was granted. Two apps: the Sandbox app for test workspaces and
  the production app (:mod:`app.social.tiktok` says which one serves whom).

The ``state`` is random, kept 10 minutes in Redis with the tenant, user and
platform, and consumed once: a callback without a live state is refused.

The callback does not finish the connection: it parks the code (encrypted, 5 minutes) under
a one-use ticket and sends the browser back to the Studio, where the signed-in session hands
the ticket in. Only the person who started may finish, so nobody can be led to connect their
account to someone else's workspace.
"""

from __future__ import annotations

import json
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from app.common.cache import get_cache
from app.core.config import Settings
from app.core.logging import get_logger
from app.social.models import ConnectionEnvironment
from app.social.port import ChannelStats, PlatformUnavailableError, SocialError
from app.social.tokens import TokenCipher

__all__ = [
    "GOOGLE_SCOPES",
    "GRAPH",
    "INSTAGRAM_GRAPH",
    "INSTAGRAM_SCOPES",
    "INSTAGRAM_USER_FIELDS",
    "META_SCOPES",
    "TIKTOK_API",
    "TIKTOK_SCOPES",
    "TIKTOK_USER_FIELDS",
    "Grant",
    "GrantRefusedError",
    "NothingToConnectError",
    "OAuthState",
    "authorize_url",
    "consume_state",
    "exchange_code",
    "instagram_profile",
    "login_configured",
    "new_state",
    "park_code",
    "redirect_uri",
    "refresh_grant",
    "refresh_instagram",
    "revoke_facebook",
    "revoke_grant",
    "take_ticket",
    "tiktok_profile",
    "tiktok_user_fields",
]

log = get_logger(__name__)

#: The version the Messenger and WhatsApp side uses too (``META_GRAPH_API_VERSION``). Meta
#: removes a version about two years after its release: v21 ends on 2027-01-21.
GRAPH_VERSION = "v26.0"
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
META_DIALOG = f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth"
META_SCOPES = ("pages_show_list", "pages_read_engagement", "read_insights")
INSTAGRAM_AUTH = "https://www.instagram.com/oauth/authorize"
INSTAGRAM_TOKEN = "https://api.instagram.com/oauth/access_token"  # noqa: S105
INSTAGRAM_HOST = "https://graph.instagram.com"
INSTAGRAM_GRAPH = f"{INSTAGRAM_HOST}/{GRAPH_VERSION}"
INSTAGRAM_SCOPES = ("instagram_business_basic", "instagram_business_manage_insights")
INSTAGRAM_USER_FIELDS = (
    "id,user_id,username,name,account_type,profile_picture_url,"
    "followers_count,follows_count,media_count"
)
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"  # noqa: S105
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_SCOPES = ("https://www.googleapis.com/auth/youtube.readonly",)
TIKTOK_AUTH = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_API = "https://open.tiktokapis.com/v2"
#: What each scope lets us read about the account (TikTok "Get User Info", v2).
TIKTOK_USER_FIELDS: dict[str, tuple[str, ...]] = {
    "user.info.basic": ("open_id", "avatar_url", "display_name"),
    "user.info.profile": ("bio_description", "profile_deep_link", "is_verified", "username"),
    "user.info.stats": ("follower_count", "following_count", "likes_count", "video_count"),
}
TIKTOK_SCOPES = (*TIKTOK_USER_FIELDS, "video.list")
#: TikTok's answers that say this grant is over. Anything else (an outage, a rate limit,
#: a mistake in our own keys) says nothing about the creator's permission.
_GRANT_OVER = frozenset({"invalid_grant", "access_token_invalid", "access_denied"})
_STATE_KEY = "social:oauth:{state}"
_STATE_TTL = 600
_USED_KEY = "social:oauth:used:{value}"
_TICKET_KEY = "social:oauth:ticket:{ticket}"
_TICKET_TTL = 300
#: Whose login the platform the creator picks goes through (also the callback's path).
OAUTH_PROVIDERS = {
    "youtube": "google",
    "facebook_page": "meta",
    "instagram": "instagram",
    "tiktok": "tiktok",
}


@dataclass(frozen=True, slots=True)
class OAuthState:
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    platform: str
    environment: str = ConnectionEnvironment.PRODUCTION
    #: Where the browser goes back to: the web Studio, or the phone app.
    client: str = "web"


class GrantRefusedError(PlatformUnavailableError):
    """The platform says this grant is over: only the creator can give a new one."""


class NothingToConnectError(SocialError):
    """The login worked, but it holds nothing we can follow: no YouTube channel, no Page the
    person may see the numbers of, or an Instagram account that is not a professional one."""

    code = "SOCIAL_NOTHING_TO_CONNECT"


@dataclass(frozen=True, slots=True)
class Account:
    """One connectable account a grant gives access to."""

    platform: str
    external_account_id: str
    name: str | None
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    expires_in: int | None = None
    refresh_expires_in: int | None = None
    followers: int | None = None
    handle: str | None = None
    #: Everything the account says about itself, as far as it was allowed.
    profile: ChannelStats | None = None
    #: The person's id at Meta for this app: their data deletion requests name it.
    provider_user_id: str | None = None


@dataclass(frozen=True, slots=True)
class Grant:
    scopes: tuple[str, ...]
    accounts: list[Account]


def redirect_uri(platform: str, settings: Settings) -> str:
    provider = OAUTH_PROVIDERS[platform]
    return f"{settings.public_base_url.rstrip('/')}/v1/social/oauth/{provider}/callback"


def _meta_credentials(settings: Settings) -> tuple[str, str]:
    if settings.meta_app_id is None or settings.meta_app_secret is None:
        raise PlatformUnavailableError("Meta app not configured", reason="META_APP_REVIEW_REQUIRED")
    return settings.meta_app_id, settings.meta_app_secret.get_secret_value()


def _tiktok_credentials(settings: Settings, environment: str) -> tuple[str, str]:
    key, secret = settings.tiktok_client_key, settings.tiktok_client_secret
    if environment == ConnectionEnvironment.SANDBOX:
        key, secret = settings.tiktok_sandbox_client_key, settings.tiktok_sandbox_client_secret
    if key is None or secret is None:
        raise PlatformUnavailableError(
            "TikTok app not configured", reason="TIKTOK_APP_APPROVAL_REQUIRED"
        )
    return key, secret.get_secret_value()


def _instagram_credentials(settings: Settings) -> tuple[str, str]:
    if settings.instagram_app_id is None or settings.instagram_app_secret is None:
        raise PlatformUnavailableError(
            "Instagram app not configured", reason="META_APP_REVIEW_REQUIRED"
        )
    return settings.instagram_app_id, settings.instagram_app_secret.get_secret_value()


def _google_credentials(settings: Settings) -> tuple[str, str]:
    key, secret = settings.youtube_oauth_client_id, settings.youtube_oauth_client_secret
    if key is None or secret is None:
        raise PlatformUnavailableError(
            "Google client not configured", reason="YOUTUBE_OAUTH_CLIENT_REQUIRED"
        )
    return key, secret.get_secret_value()


def login_configured(platform: str, settings: Settings) -> bool:
    """Whether this platform's own login page can be opened at all (TikTok asks elsewhere)."""
    try:
        if platform == "youtube":
            _google_credentials(settings)
        elif platform == "facebook_page":
            _meta_credentials(settings)
        elif platform == "instagram":
            _instagram_credentials(settings)
    except PlatformUnavailableError:
        return False
    return True


def tiktok_user_fields(scopes: Iterable[str]) -> str:
    """The profile fields these scopes allow. Asking for one more fails the whole call."""
    granted = set(scopes) or set(TIKTOK_SCOPES)
    return ",".join(
        f for scope, names in TIKTOK_USER_FIELDS.items() if scope in granted for f in names
    )


def _count(value: Any) -> int | None:
    number = _int(value)
    return number if number is not None and number >= 0 else None


def _https(value: Any) -> str | None:
    url = str(value or "").strip()
    return url if url.startswith("https://") else None


def tiktok_profile(user: dict[str, Any], account_id: str) -> ChannelStats:
    """TikTok's ``user`` object as our profile. What it left out stays ``None``."""
    handle = str(user.get("username") or "").strip() or None
    verified = user.get("is_verified")
    return ChannelStats(
        platform="tiktok",
        channel_id=str(user.get("open_id") or account_id),
        title=user.get("display_name"),
        handle=handle,
        followers=_count(user.get("follower_count")),
        video_count=_count(user.get("video_count")),
        description=user.get("bio_description"),
        thumbnail_url=_https(user.get("avatar_url")),
        following=_count(user.get("following_count")),
        likes_total=_count(user.get("likes_count")),
        is_verified=verified if isinstance(verified, bool) else None,
        profile_url=(
            f"https://www.tiktok.com/@{handle}" if handle else _https(user.get("profile_deep_link"))
        ),
    )


async def new_state(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    platform: str,
    environment: str = ConnectionEnvironment.PRODUCTION,
    client: str = "web",
) -> str:
    state = secrets.token_urlsafe(24)
    payload = json.dumps(
        {"t": str(tenant_id), "u": str(user_id), "p": platform, "e": environment, "b": client}
    )
    await get_cache().set(_STATE_KEY.format(state=state), payload, ttl_seconds=_STATE_TTL)
    return state


def _state(raw: str) -> OAuthState:
    data = json.loads(raw)
    return OAuthState(
        uuid.UUID(data["t"]),
        uuid.UUID(data["u"]),
        str(data["p"]),
        str(data.get("e") or ConnectionEnvironment.PRODUCTION),
        str(data.get("b") or "web"),
    )


async def _take(key: str, value: str, ttl: int) -> str | None:
    """Read a one-use value. Two requests at the same moment: only the first gets it."""
    if not value or len(value) > 64:
        return None
    cache = get_cache()
    raw = await cache.get(key)
    if raw is None:
        return None
    if not await cache.set_if_absent(_USED_KEY.format(value=value), "1", ttl_seconds=ttl):
        return None
    await cache.delete(key)
    return raw


async def consume_state(state: str) -> OAuthState | None:
    raw = await _take(_STATE_KEY.format(state=state), state, _STATE_TTL)
    return None if raw is None else _state(raw)


async def park_code(state: OAuthState, code: str, settings: Settings) -> str:
    """Keep the platform's code until the session that started hands in the ticket."""
    ticket = secrets.token_urlsafe(24)
    key = _TICKET_KEY.format(ticket=ticket)
    payload = json.dumps(
        {
            "t": str(state.tenant_id),
            "u": str(state.user_id),
            "p": state.platform,
            "e": state.environment,
            "b": state.client,
            "c": TokenCipher(settings).encrypt(code, context=key),
        }
    )
    await get_cache().set(key, payload, ttl_seconds=_TICKET_TTL)
    return ticket


async def take_ticket(
    ticket: str, *, tenant_id: uuid.UUID, user_id: uuid.UUID, settings: Settings
) -> tuple[OAuthState, str] | None:
    """The state and the code of a ticket, once, and only for the person who started. A
    ticket shown by anyone else is used up: it was meant for a different session."""
    key = _TICKET_KEY.format(ticket=ticket)
    raw = await _take(key, ticket, _TICKET_TTL)
    if raw is None:
        return None
    state = _state(raw)
    if (state.tenant_id, state.user_id) != (tenant_id, user_id):
        return None
    return state, TokenCipher(settings).decrypt(str(json.loads(raw)["c"]), context=key)


def authorize_url(
    platform: str,
    state: str,
    settings: Settings,
    environment: str = ConnectionEnvironment.PRODUCTION,
) -> str:
    provider = OAUTH_PROVIDERS[platform]
    if provider == "meta":
        app_id, _ = _meta_credentials(settings)
        query = {
            "client_id": app_id,
            "redirect_uri": redirect_uri(platform, settings),
            "state": state,
            "response_type": "code",
            "scope": ",".join(META_SCOPES),
            # Someone who left a permission out last time is asked for it again.
            "auth_type": "rerequest",
        }
        return f"{META_DIALOG}?{urlencode(query)}"
    if provider == "instagram":
        app_id, _ = _instagram_credentials(settings)
        query = {
            "client_id": app_id,
            "redirect_uri": redirect_uri(platform, settings),
            "state": state,
            "response_type": "code",
            "scope": ",".join(INSTAGRAM_SCOPES),
        }
        return f"{INSTAGRAM_AUTH}?{urlencode(query)}"
    if provider == "google":
        client_id, _ = _google_credentials(settings)
        query = {
            "client_id": client_id,
            "redirect_uri": redirect_uri(platform, settings),
            "state": state,
            "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES),
            # One look at whose channel it is: no lasting access is asked for.
            "access_type": "online",
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH}?{urlencode(query)}"
    key, _ = _tiktok_credentials(settings, environment)
    query = {
        "client_key": key,
        "redirect_uri": redirect_uri(platform, settings),
        "state": state,
        "response_type": "code",
        "scope": ",".join(TIKTOK_SCOPES),
        # Always show TikTok's own page: the creator sees which account and what is asked,
        # and can switch to a second account.
        "disable_auto_auth": "1",
    }
    return f"{TIKTOK_AUTH}?{urlencode(query)}"


async def _json(response: httpx.Response, what: str) -> dict[str, Any]:
    if response.status_code != 200:
        raise PlatformUnavailableError(f"{what} failed", reason=f"HTTP_{response.status_code}")
    data = response.json()
    error = data.get("error") if isinstance(data, dict) else "malformed"
    # TikTok answers every call with an ``error`` object whose code is "ok".
    if not isinstance(data, dict) or (
        error and not (isinstance(error, dict) and error.get("code") == "ok")
    ):
        raise PlatformUnavailableError(f"{what} refused", reason="OAUTH_REFUSED")
    return data


async def _tiktok_token(http: httpx.AsyncClient, path: str, form: dict[str, str]) -> dict[str, Any]:
    """One call to TikTok's token service. Its errors are flat (``{"error": "invalid_grant",
    "error_description": ...}``), unlike the other APIs' ``error`` object. No message or
    log line carries the form: it holds the secret."""
    try:
        response = await http.post(f"{TIKTOK_API}/oauth/{path}/", data=form)
    except httpx.HTTPError as exc:
        raise PlatformUnavailableError("TikTok did not answer", reason="NETWORK") from exc
    try:
        data = response.json() if response.content else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    error = data.get("error")
    code = str((error.get("code") if isinstance(error, dict) else error) or "")
    if code and code != "ok":
        if code in _GRANT_OVER:
            raise GrantRefusedError("TikTok refused the grant", reason=code.upper()[:40])
        raise PlatformUnavailableError("TikTok refused the call", reason=code.upper()[:40])
    if response.status_code != 200:
        raise PlatformUnavailableError(
            "TikTok's token service failed", reason=f"HTTP_{response.status_code}"
        )
    return data


async def _ask(
    http: httpx.AsyncClient, method: str, url: str, what: str, **kw: Any
) -> dict[str, Any]:
    try:
        response = await http.request(method, url, **kw)
    except httpx.HTTPError as exc:
        raise PlatformUnavailableError(f"{what}: no answer", reason="NETWORK") from exc
    return await _json(response, what)


async def _youtube_grant(
    code: str, redirect: str, settings: Settings, http: httpx.AsyncClient
) -> Grant:
    """Whose channel it is, then the permission is handed back at once."""
    client_id, secret = _google_credentials(settings)
    data = await _ask(
        http,
        "POST",
        GOOGLE_TOKEN,
        "Google code exchange",
        data={
            "client_id": client_id,
            "client_secret": secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect,
        },
    )
    token = str(data.get("access_token") or "")
    if not token:
        raise PlatformUnavailableError("Google gave no token", reason="BAD_ANSWER")
    try:
        if GOOGLE_SCOPES[0] not in str(data.get("scope") or "").split():
            raise NothingToConnectError("the YouTube permission was left out")
        found = await _ask(
            http,
            "GET",
            "https://www.googleapis.com/youtube/v3/channels",
            "YouTube channels",
            params={"part": "id,snippet", "mine": "true", "maxResults": "50"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        try:
            await http.post(GOOGLE_REVOKE, data={"token": token})
        except httpx.HTTPError:
            log.warning("youtube: the login was not revoked; its token ends within the hour")
    accounts = [
        Account(
            "youtube",
            str(item["id"]),
            (item.get("snippet") or {}).get("title"),
            access_token="",
            handle=(item.get("snippet") or {}).get("customUrl"),
        )
        for item in found.get("items") or []
        if isinstance(item, dict) and item.get("id")
    ]
    if not accounts:
        raise NothingToConnectError("this Google account has no YouTube channel")
    return Grant(GOOGLE_SCOPES, accounts)


async def _facebook_grant(
    code: str, redirect: str, settings: Settings, http: httpx.AsyncClient
) -> Grant:
    app_id, secret = _meta_credentials(settings)
    keys = {"client_id": app_id, "client_secret": secret}
    short = await _ask(
        http,
        "GET",
        f"{GRAPH}/oauth/access_token",
        "Meta code exchange",
        params={**keys, "redirect_uri": redirect, "code": code},
    )
    long = await _ask(
        http,
        "GET",
        f"{GRAPH}/oauth/access_token",
        "Meta long-lived token",
        params={
            **keys,
            "grant_type": "fb_exchange_token",
            "fb_exchange_token": str(short["access_token"]),
        },
    )
    token = str(long["access_token"])
    me = await _ask(
        http, "GET", f"{GRAPH}/me", "Meta user", params={"fields": "id", "access_token": token}
    )
    allowed = await _ask(
        http, "GET", f"{GRAPH}/me/permissions", "Meta permissions", params={"access_token": token}
    )
    scopes = tuple(
        str(p.get("permission"))
        for p in allowed.get("data") or []
        if isinstance(p, dict) and p.get("status") == "granted"
    )
    pages = await _ask(
        http,
        "GET",
        f"{GRAPH}/me/accounts",
        "Meta pages",
        params={
            "fields": "id,name,username,access_token,tasks,followers_count,link",
            "limit": "100",
            "access_token": token,
        },
    )
    accounts = [
        Account(
            "facebook_page",
            str(page["id"]),
            page.get("name"),
            str(page["access_token"]),
            followers=_count(page.get("followers_count")),
            handle=page.get("username"),
            provider_user_id=str(me.get("id") or "") or None,
        )
        for page in pages.get("data") or []
        # The numbers need the ANALYZE task on the Page.
        if page.get("access_token") and "ANALYZE" in (page.get("tasks") or [])
    ]
    if not accounts:
        raise NothingToConnectError("no Page this person may see the numbers of")
    return Grant(tuple(s for s in META_SCOPES if s in scopes), accounts)


def instagram_profile(user: dict[str, Any], account_id: str) -> ChannelStats:
    handle = str(user.get("username") or "").strip() or None
    return ChannelStats(
        platform="instagram",
        channel_id=account_id,
        title=str(user.get("name") or "").strip() or handle,
        handle=handle,
        followers=_count(user.get("followers_count")),
        video_count=_count(user.get("media_count")),
        thumbnail_url=_https(user.get("profile_picture_url")),
        following=_count(user.get("follows_count")),
        profile_url=f"https://www.instagram.com/{handle}/" if handle else None,
    )


async def _instagram_grant(
    code: str, redirect: str, settings: Settings, http: httpx.AsyncClient
) -> Grant:
    app_id, secret = _instagram_credentials(settings)
    answer = await _ask(
        http,
        "POST",
        INSTAGRAM_TOKEN,
        "Instagram code exchange",
        data={
            "client_id": app_id,
            "client_secret": secret,
            "grant_type": "authorization_code",
            "redirect_uri": redirect,
            # Instagram puts "#_" behind the code; it is not part of it.
            "code": code.removesuffix("#_"),
        },
    )
    # The documented answer is wrapped in a list; the flat form is answered too.
    wrapped = answer.get("data")
    short = wrapped[0] if isinstance(wrapped, list) and wrapped else answer
    if not isinstance(short, dict) or not short.get("access_token"):
        raise PlatformUnavailableError("Instagram gave no token", reason="BAD_ANSWER")
    granted = short.get("permissions") or ""
    names = granted if isinstance(granted, list) else str(granted).split(",")
    scopes = tuple(str(name).strip() for name in names if str(name).strip())
    long = await _ask(
        http,
        "GET",
        f"{INSTAGRAM_HOST}/access_token",
        "Instagram long-lived token",
        params={
            "grant_type": "ig_exchange_token",
            "client_secret": secret,
            "access_token": str(short["access_token"]),
        },
    )
    token = str(long.get("access_token") or "")
    if not token:
        raise PlatformUnavailableError("Instagram gave no token", reason="BAD_ANSWER")
    user = await _ask(
        http,
        "GET",
        f"{INSTAGRAM_GRAPH}/me",
        "Instagram user",
        params={"fields": INSTAGRAM_USER_FIELDS, "access_token": token},
    )
    account_id = str(user.get("user_id") or user.get("id") or "")
    if not account_id:
        raise NothingToConnectError("not an Instagram professional account")
    profile = instagram_profile(user, account_id)
    return Grant(
        scopes,
        [
            Account(
                "instagram",
                account_id,
                profile.title,
                token,
                expires_in=_int(long.get("expires_in")),
                followers=profile.followers,
                handle=profile.handle,
                profile=profile,
                provider_user_id=str(user.get("id") or short.get("user_id") or "") or None,
            )
        ],
    )


async def exchange_code(
    platform: str,
    code: str,
    settings: Settings,
    http: httpx.AsyncClient,
    environment: str = ConnectionEnvironment.PRODUCTION,
) -> Grant:
    provider = OAUTH_PROVIDERS[platform]
    redirect = redirect_uri(platform, settings)
    if provider == "google":
        return await _youtube_grant(code, redirect, settings, http)
    if provider == "meta":
        return await _facebook_grant(code, redirect, settings, http)
    if provider == "instagram":
        return await _instagram_grant(code, redirect, settings, http)
    key, secret = _tiktok_credentials(settings, environment)
    data = await _tiktok_token(
        http,
        "token",
        {
            "client_key": key,
            "client_secret": secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect,
        },
    )
    if not data.get("access_token") or not data.get("open_id"):
        raise PlatformUnavailableError("TikTok gave no token", reason="BAD_ANSWER")
    token = str(data["access_token"])
    scopes = tuple(s.strip() for s in str(data.get("scope") or "").split(",") if s.strip())
    try:
        answer = await http.get(
            f"{TIKTOK_API}/user/info/",
            params={"fields": tiktok_user_fields(scopes)},
            headers={"Authorization": f"Bearer {token}"},
        )
    except httpx.HTTPError as exc:
        raise PlatformUnavailableError("TikTok did not answer", reason="NETWORK") from exc
    info = ((await _json(answer, "TikTok user")).get("data") or {}).get("user") or {}
    if info.get("open_id") and str(info["open_id"]) != str(data["open_id"]):
        raise PlatformUnavailableError("TikTok named two accounts", reason="ACCOUNT_MISMATCH")
    return Grant(
        scopes,
        [
            Account(
                "tiktok",
                str(data["open_id"]),
                info.get("display_name"),
                token,
                refresh_token=data.get("refresh_token"),
                expires_in=_int(data.get("expires_in")),
                refresh_expires_in=_int(data.get("refresh_expires_in")),
                followers=_int(info.get("follower_count")),
                handle=info.get("username"),
                profile=tiktok_profile(info, str(data["open_id"])),
            )
        ],
    )


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


async def refresh_grant(
    platform: str,
    refresh_token: str,
    settings: Settings,
    http: httpx.AsyncClient,
    environment: str = ConnectionEnvironment.PRODUCTION,
) -> Account:
    """TikTok only: Page tokens from a long-lived user token do not expire, and Instagram's
    token renews itself (:func:`refresh_instagram`). The answer
    carries a new refresh token and the old one stops working at once: store it.
    :class:`GrantRefusedError` when the grant is over; any other error is worth a retry."""
    if OAUTH_PROVIDERS.get(platform) != "tiktok":
        raise SocialError("this platform has no refresh flow")
    key, secret = _tiktok_credentials(settings, environment)
    data = await _tiktok_token(
        http,
        "token",
        {
            "client_key": key,
            "client_secret": secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
    )
    if not data.get("access_token"):
        raise PlatformUnavailableError("TikTok gave no token", reason="BAD_ANSWER")
    return Account(
        "tiktok",
        str(data.get("open_id") or ""),
        None,
        str(data["access_token"]),
        refresh_token=data.get("refresh_token"),
        expires_in=_int(data.get("expires_in")),
        refresh_expires_in=_int(data.get("refresh_expires_in")),
    )


async def revoke_grant(
    access_token: str, settings: Settings, http: httpx.AsyncClient, environment: str
) -> None:
    """TikTok only: take ecomsbd off the creator's list of connected apps."""
    key, secret = _tiktok_credentials(settings, environment)
    await _tiktok_token(
        http, "revoke", {"client_key": key, "client_secret": secret, "token": access_token}
    )


async def refresh_instagram(access_token: str, http: httpx.AsyncClient) -> Account:
    """A new 60-day token for one that is at least a day old and still valid. There is no
    refresh token. :class:`GrantRefusedError` when only the creator can connect again."""
    try:
        response = await http.get(
            f"{INSTAGRAM_HOST}/refresh_access_token",
            params={"grant_type": "ig_refresh_token", "access_token": access_token},
        )
    except httpx.HTTPError as exc:
        raise PlatformUnavailableError("Instagram did not answer", reason="NETWORK") from exc
    try:
        data = response.json()
    except ValueError:
        data = {}
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict) and error.get("code") == 190:
        raise GrantRefusedError("Instagram ended the grant", reason="TOKEN_EXPIRED")
    if response.status_code != 200 or not isinstance(data, dict) or not data.get("access_token"):
        raise PlatformUnavailableError(
            "Instagram did not renew the token", reason=f"HTTP_{response.status_code}"
        )
    return Account(
        "instagram", "", None, str(data["access_token"]), expires_in=_int(data.get("expires_in"))
    )


async def revoke_facebook(
    provider_user_id: str, settings: Settings, http: httpx.AsyncClient
) -> None:
    """Take ecomsbd off the person's connected apps at Facebook (every Page at once)."""
    app_id, secret = _meta_credentials(settings)
    await _ask(
        http,
        "DELETE",
        f"{GRAPH}/{provider_user_id}/permissions",
        "Meta revoke",
        params={"access_token": f"{app_id}|{secret}"},
    )
