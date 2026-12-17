"""V6 route access (spec §2.1, §6.6): the role permission for the workspace kind
and the flags. A shop needs ``market_enabled`` and ``hire_enabled``; a creator
workspace needs ``hire_enabled`` (both TENANT-scoped, default off)."""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import Depends

from app.api.deps import DbSession, Principal, get_tenant_principal
from app.common.feature_flags import FeatureFlagService, FlagKey
from app.core.errors import AppError, ErrorCode, ForbiddenError
from app.social.port import (
    ContentNotFoundError,
    PlatformUnavailableError,
    QuotaExhaustedError,
    SocialError,
    UnsupportedUrlError,
    manifests,
)
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

__all__ = ["hire_access", "social_errors"]

#: A platform ecomsbd has not opened (its switch, key or app review): trying again
#: changes nothing, so the creator is told that instead of "try again later".
_NOT_OPEN = {"FLAG_OFF", *(m.blocked_code for m in manifests().values() if m.blocked_code)}


def hire_access(
    seller: Permission | tuple[Permission, ...],
    creator: Permission = Permission.MARKET_MANAGE,
    *,
    building: bool = False,
) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """``seller`` may name several permissions: any one of them lets a shop in.

    ``building`` (WP "Two personas"): a creator's own profile work (channels, rate
    card, media kit, portfolio, hire settings) needs no approval, so a creator
    waiting for support can get ready; everything that reaches a shop or the
    public keeps the ``hire_enabled`` check an approval turns on."""
    wanted = seller if isinstance(seller, tuple) else (seller,)

    async def _dependency(
        principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
    ) -> Principal:
        is_creator = principal.tenant_kind == str(TenantKind.CREATOR)
        needed = (creator,) if is_creator else wanted
        if not any(principal.can(p) for p in needed):
            raise ForbiddenError(f"Your role does not allow {needed[0]}")
        flags = FeatureFlagService(db)
        if not is_creator and not await flags.is_enabled(
            FlagKey.MARKET_ENABLED, tenant_id=principal.tenant_id
        ):
            raise ForbiddenError(code=ErrorCode.MARKET_DISABLED)
        if building and is_creator:
            return principal
        from app.network.service import creator_waiting

        if await creator_waiting(db, principal.tenant_kind, principal.tenant_id):
            raise ForbiddenError(
                "Support has not approved this Studio yet", code=ErrorCode.HIRE_DISABLED
            )
        if not await flags.is_enabled(FlagKey.HIRE_ENABLED, tenant_id=principal.tenant_id):
            raise ForbiddenError(code=ErrorCode.HIRE_DISABLED)
        return principal

    return _dependency


@contextmanager
def social_errors() -> Iterator[None]:
    """Adapter failures as API errors; the reason code goes in ``details``."""
    try:
        yield
    except QuotaExhaustedError as exc:
        raise AppError(code=ErrorCode.SOCIAL_QUOTA_EXHAUSTED) from exc
    except PlatformUnavailableError as exc:
        if exc.reason in _NOT_OPEN:
            raise AppError(
                "This platform is not open on ecomsbd yet.",
                code=ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE,
                details={"reason": exc.reason},
                retryable=False,
                message_bn="এই প্ল্যাটফর্ম এখনো ecomsbd-এ চালু হয়নি।",
            ) from exc
        raise AppError(
            code=ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE, details={"reason": exc.reason}
        ) from exc
    except (UnsupportedUrlError, ContentNotFoundError) as exc:
        reason = "not_found" if isinstance(exc, ContentNotFoundError) else "unsupported"
        raise AppError(code=ErrorCode.SOCIAL_URL_UNSUPPORTED, details={"reason": reason}) from exc
    except SocialError as exc:
        raise AppError(code=ErrorCode.SOCIAL_PLATFORM_UNAVAILABLE) from exc
