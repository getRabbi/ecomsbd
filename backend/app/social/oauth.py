"""OAuth for connected platforms (V6 WP-H1.2, ADR 0010).

* Meta (Facebook Login): authorize → code → short-lived user token → long-lived
  user token (``fb_exchange_token``) → the Pages the creator manages
  (``/me/accounts``, page tokens with the ANALYZE task) and each Page's
  Instagram professional account. Scopes: ``pages_show_list``,
  ``pages_read_engagement``, ``read_insights``, ``instagram_basic``,
  ``instagram_manage_insights``. Live use waits for App Review:
  ``BLOCKED: META_APP_REVIEW_REQUIRED``.
* TikTok (Login Kit v2): authorize → code → access token (24 h) + refresh token
  (365 days); scopes ``user.info.basic``, ``video.list``. Live use waits for app
  approval: ``BLOCKED: TIKTOK_APP_APPROVAL_REQUIRED``.

The ``state`` is random, kept 10 minutes in Redis with the tenant, user and
platform, and consumed once: a callback without a live state is refused.
"""

from __future__ import annotations

import json
import secrets
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from app.common.cache import get_cache
from app.core.config import Settings
from app.social.port import PlatformUnavailableError, SocialError

__all__ = [
    "GRAPH",
    "META_SCOPES",
    "TIKTOK_API",
    "TIKTOK_SCOPES",
    "Grant",
    "OAuthState",
    "authorize_url",
    "consume_state",
    "exchange_code",
    "new_state",
    "redirect_uri",
    "refresh_grant",
]

GRAPH = "https://graph.facebook.com/v21.0"
META_DIALOG = "https://www.facebook.com/v21.0/dialog/oauth"
META_SCOPES = (
    "pages_show_list",
    "pages_read_engagement",
    "read_insights",
    "instagram_basic",
    "instagram_manage_insights",
)
TIKTOK_AUTH = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_API = "https://open.tiktokapis.com/v2"
TIKTOK_SCOPES = ("user.info.basic", "video.list")
_STATE_KEY = "social:oauth:{state}"
_STATE_TTL = 600
#: The platform the creator picks; Meta's one login yields Pages and Instagram.
OAUTH_PROVIDERS = {"facebook_page": "meta", "instagram": "meta", "tiktok": "tiktok"}


@dataclass(frozen=True, slots=True)
class OAuthState:
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    platform: str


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


def _tiktok_credentials(settings: Settings) -> tuple[str, str]:
    if settings.tiktok_client_key is None or settings.tiktok_client_secret is None:
        raise PlatformUnavailableError(
            "TikTok app not configured", reason="TIKTOK_APP_APPROVAL_REQUIRED"
        )
    return settings.tiktok_client_key, settings.tiktok_client_secret.get_secret_value()


async def new_state(tenant_id: uuid.UUID, user_id: uuid.UUID, platform: str) -> str:
    state = secrets.token_urlsafe(24)
    payload = json.dumps({"t": str(tenant_id), "u": str(user_id), "p": platform})
    await get_cache().set(_STATE_KEY.format(state=state), payload, ttl_seconds=_STATE_TTL)
    return state


async def consume_state(state: str) -> OAuthState | None:
    if not state or len(state) > 64:
        return None
    key = _STATE_KEY.format(state=state)
    cache = get_cache()
    raw = await cache.get(key)
    if raw is None:
        return None
    await cache.delete(key)
    data = json.loads(raw)
    return OAuthState(uuid.UUID(data["t"]), uuid.UUID(data["u"]), str(data["p"]))


def authorize_url(platform: str, state: str, settings: Settings) -> str:
    provider = OAUTH_PROVIDERS[platform]
    if provider == "meta":
        app_id, _ = _meta_credentials(settings)
        query = {
            "client_id": app_id,
            "redirect_uri": redirect_uri(platform, settings),
            "state": state,
            "response_type": "code",
            "scope": ",".join(META_SCOPES),
        }
        return f"{META_DIALOG}?{urlencode(query)}"
    key, _ = _tiktok_credentials(settings)
    query = {
        "client_key": key,
        "redirect_uri": redirect_uri(platform, settings),
        "state": state,
        "response_type": "code",
        "scope": ",".join(TIKTOK_SCOPES),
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


async def exchange_code(
    platform: str, code: str, settings: Settings, http: httpx.AsyncClient
) -> Grant:
    provider = OAUTH_PROVIDERS[platform]
    redirect = redirect_uri(platform, settings)
    if provider == "meta":
        app_id, secret = _meta_credentials(settings)
        short = await _json(
            await http.get(
                f"{GRAPH}/oauth/access_token",
                params={
                    "client_id": app_id,
                    "client_secret": secret,
                    "redirect_uri": redirect,
                    "code": code,
                },
            ),
            "Meta code exchange",
        )
        long = await _json(
            await http.get(
                f"{GRAPH}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": app_id,
                    "client_secret": secret,
                    "fb_exchange_token": short["access_token"],
                },
            ),
            "Meta long-lived token",
        )
        user_token = str(long["access_token"])
        pages = await _json(
            await http.get(
                f"{GRAPH}/me/accounts",
                params={
                    "fields": "id,name,access_token,tasks,followers_count,"
                    "instagram_business_account{id,username,followers_count}",
                    "access_token": user_token,
                },
            ),
            "Meta pages",
        )
        accounts: list[Account] = []
        for page in pages.get("data") or []:
            if "ANALYZE" not in (page.get("tasks") or []):
                continue  # insights need the ANALYZE task on the Page
            token = str(page["access_token"])
            accounts.append(
                Account(
                    "facebook_page",
                    str(page["id"]),
                    page.get("name"),
                    token,
                    followers=page.get("followers_count"),
                )
            )
            ig = page.get("instagram_business_account") or {}
            if ig.get("id"):
                accounts.append(
                    Account(
                        "instagram",
                        str(ig["id"]),
                        ig.get("username"),
                        token,
                        followers=ig.get("followers_count"),
                        handle=ig.get("username"),
                    )
                )
        return Grant(META_SCOPES, accounts)
    key, secret = _tiktok_credentials(settings)
    data = await _json(
        await http.post(
            f"{TIKTOK_API}/oauth/token/",
            data={
                "client_key": key,
                "client_secret": secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect,
            },
        ),
        "TikTok code exchange",
    )
    token = str(data["access_token"])
    user = await _json(
        await http.get(
            f"{TIKTOK_API}/user/info/",
            params={"fields": "open_id,display_name,username,follower_count,video_count"},
            headers={"Authorization": f"Bearer {token}"},
        ),
        "TikTok user",
    )
    info = (user.get("data") or {}).get("user") or {}
    scopes = tuple(str(s) for s in str(data.get("scope") or "").split(",") if s)
    return Grant(
        scopes,
        [
            Account(
                "tiktok",
                str(data.get("open_id") or info.get("open_id")),
                info.get("display_name"),
                token,
                refresh_token=data.get("refresh_token"),
                expires_in=_int(data.get("expires_in")),
                refresh_expires_in=_int(data.get("refresh_expires_in")),
                followers=_int(info.get("follower_count")),
                handle=info.get("username"),
            )
        ],
    )


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


async def refresh_grant(
    platform: str, refresh_token: str, settings: Settings, http: httpx.AsyncClient
) -> Account:
    """TikTok only: Meta page tokens from a long-lived user token do not expire."""
    if OAUTH_PROVIDERS.get(platform) != "tiktok":
        raise SocialError("this platform has no refresh flow")
    key, secret = _tiktok_credentials(settings)
    data = await _json(
        await http.post(
            f"{TIKTOK_API}/oauth/token/",
            data={
                "client_key": key,
                "client_secret": secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        ),
        "TikTok refresh",
    )
    return Account(
        "tiktok",
        str(data.get("open_id") or ""),
        None,
        str(data["access_token"]),
        refresh_token=data.get("refresh_token"),
        expires_in=_int(data.get("expires_in")),
        refresh_expires_in=_int(data.get("refresh_expires_in")),
    )
