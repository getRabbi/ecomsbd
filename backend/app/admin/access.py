"""The login in front of the staff panel (Cloudflare Access).

Access lets a person through after they prove an e-mail address, and signs a token that
says so. The panel's Worker passes it on as ``Cf-Access-Jwt-Assertion``. Only the signature
makes it worth anything: the API host is public, so anyone can send the header.

The API also keeps the group that Access lets in equal to the panel's own people, when a
token for it is configured, so inviting somebody is one step.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache

import httpx
import jwt
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.models import PlatformAdmin
from app.auth.identities import normalize_email
from app.auth.supabase import SigningKeys
from app.core.config import Settings
from app.core.errors import AuthenticationError, ErrorCode
from app.core.logging import get_logger

__all__ = ["AccessIdentity", "AccessVerifier", "access_verifier", "sync_group", "verify_access"]

log = get_logger(__name__)

#: The group is written whole, its name too.
GROUP_NAME = "ecomsbd staff panel"


@dataclass(frozen=True, slots=True)
class AccessIdentity:
    subject: str
    #: ``None`` for a service token: it passes the login but is nobody by itself.
    email: str | None
    issued_at: datetime


class AccessVerifier(SigningKeys):
    def __init__(self, team: str, audience: str) -> None:
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.audience = audience
        super().__init__(self.issuer + "/cdn-cgi/access/certs")

    async def verify(self, token: str) -> AccessIdentity:
        try:
            algorithm, key = await self.signing_key(token, ("RS256",))
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                issuer=self.issuer,
                audience=self.audience,
                leeway=30,
                options={"require": ["exp", "iat", "iss", "aud"]},
            )
            # ``org`` is the team's own session, which says nothing about this application.
            if claims.get("type") != "app":
                raise ValueError("Not an application login")
            email = normalize_email(str(claims.get("email") or "")) or None
            subject = str(claims.get("sub") or claims.get("common_name") or "")
            if not subject:
                raise ValueError("Nobody")
            return AccessIdentity(subject, email, datetime.fromtimestamp(claims["iat"], UTC))
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError(
                "The login has expired", code=ErrorCode.TOKEN_EXPIRED
            ) from exc
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, OverflowError) as exc:
            raise AuthenticationError(
                "The login is not valid", code=ErrorCode.INVALID_TOKEN
            ) from exc


@lru_cache(maxsize=4)
def access_verifier(team: str, audience: str) -> AccessVerifier:
    """One per application, so its keys are read once."""
    return AccessVerifier(team, audience)


async def verify_access(token: str | None, settings: Settings) -> AccessIdentity | None:
    """Who passed the login, ``None`` when nobody did or no login is configured."""
    if not token or not settings.cf_access_team or not settings.cf_access_aud:
        return None
    return await access_verifier(settings.cf_access_team, settings.cf_access_aud).verify(token)


async def sync_group(session: AsyncSession, settings: Settings) -> str:
    """Make the group that Access lets in equal to the panel's people.

    ``done``; ``manual`` when no token is configured (somebody edits the list by hand);
    ``failed`` when Cloudflare refused. The API decides who gets in either way: the group
    is only the outer door.
    """
    account, group = settings.cf_access_account_id, settings.cf_access_group_id
    token = settings.cf_access_api_token
    if not account or not group or token is None:
        return "manual"
    people = (
        await session.scalars(sa.select(PlatformAdmin).where(PlatformAdmin.email.is_not(None)))
    ).all()
    emails = sorted({str(p.email) for p in people if p.is_usable()})
    if not emails:
        return "manual"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            answer = await client.put(
                f"https://api.cloudflare.com/client/v4/accounts/{account}/access/groups/{group}",
                headers={"Authorization": f"Bearer {token.get_secret_value()}"},
                json={
                    "name": GROUP_NAME,
                    "include": [{"email": {"email": email}} for email in emails],
                },
            )
            answer.raise_for_status()
    except httpx.HTTPError as exc:
        # The status only: the answer may repeat the addresses.
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        log.warning("staff panel group was not updated", extra={"status": status})
        return "failed"
    return "done"
