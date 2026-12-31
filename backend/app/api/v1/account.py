"""Account, privacy and device endpoints.

Master spec sections 89, 99, 100 and 101::

    PATCH  /v1/account/profile
    GET    /v1/account/devices
    POST   /v1/account/devices/{id}/revoke
    POST   /v1/account/logout-others
    GET    /v1/account/privacy
    POST   /v1/account/delete
    POST   /v1/account/delete/cancel
    GET    /v1/exports
    POST   /v1/exports
    GET    /v1/exports/{id}/download

Two properties worth stating:

*   an export link is a bearer credential, so it is issued once, stored hashed
    and expires — and the download still requires the seller's own session, so
    a forwarded link alone opens nothing;
*   deletion is scheduled, not immediate, and the response says exactly what
    will be anonymised and what will be kept.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from app.api.deps import (
    CurrentPrincipal,
    DbSession,
    EntitlementsDep,
    SettingsDep,
    TenantPrincipal,
    get_hasher,
    get_vault,
    require_permission,
)
from app.auth.apple_revocation import revoke_apple_authorization
from app.auth.models import AuthSession, Device, RevocationReason
from app.common.audit import AuditAction, record_audit
from app.core.clock import utc_now
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.exports.models import ExportJob, ExportKind
from app.exports.service import ExportService, permission_for
from app.notifications.delivery import NotificationDispatcher, NotificationPreference
from app.notifications.models import NotificationKind
from app.notifications.transport import build_push_transport, build_sms_transport
from app.privacy.models import DELETION_GRACE_DAYS
from app.privacy.service import RETENTION_NOTE, PrivacyService
from app.tenants.roles import Permission

account_router = APIRouter(prefix="/account", tags=["account"])
export_router = APIRouter(prefix="/exports", tags=["exports"])


# --------------------------------------------------------------------------- #
# Profile: name and contact phone (Q-1 F5)
# --------------------------------------------------------------------------- #


class ProfilePayload(BaseModel):
    display_name: str | None = Field(default=None, max_length=160)
    #: A Bangladeshi mobile number; an empty string removes it.
    phone: str | None = Field(default=None, max_length=20)


class ProfileResponse(BaseModel):
    display_name: str | None
    masked_phone: str | None


@account_router.patch(
    "/profile", response_model=ProfileResponse, summary="Change your name or phone"
)
async def update_profile(
    payload: ProfilePayload, principal: CurrentPrincipal, db: DbSession, settings: SettingsDep
) -> ProfileResponse:
    """The signed-in person's own name and contact phone.

    The phone is a contact detail here: phone sign-in is off, and an account that
    has no other way in (no email, Google or Apple identity: an OTP-only account)
    cannot move it from Settings, because that would move its sign-in. A number
    already on another account is refused, as the users table keeps one account
    per number. Both are audited without the number itself.
    """
    from app.auth.identities import AuthIdentity
    from app.auth.service import USER_PHONE_CONTEXT
    from app.common.phone import try_normalize_bd_phone
    from app.users.models import User

    changes = payload.model_dump(exclude_unset=True)
    user = await db.get(User, principal.user_id)
    if user is None:
        raise NotFoundError("Account not found")
    changed: list[str] = []
    if "display_name" in changes:
        name = " ".join((changes["display_name"] or "").split())
        if not 2 <= len(name) <= 80:
            raise ValidationError(
                "Write your name (2 to 80 letters)",
                details={"field": "display_name", "reason": "length"},
                message_bn="আপনার নাম লিখুন (২ থেকে ৮০ অক্ষর)",
            )
        if name != user.display_name:
            user.display_name = name
            changed.append("display_name")
    if "phone" in changes:
        raw = (changes["phone"] or "").strip()
        other_sign_in = await db.scalar(
            sa.select(AuthIdentity.id).where(AuthIdentity.user_id == user.id).limit(1)
        )
        if other_sign_in is None:
            raise ForbiddenError(
                "This account signs in with its phone number; ask support to change it",
                details={"field": "phone", "reason": "sign_in_phone"},
                message_bn="এই অ্যাকাউন্টে ফোন নম্বর দিয়ে সাইন ইন হয়; বদলাতে সাপোর্টে জানান",
            )
        if not raw:
            if user.phone_search_hmac is not None:
                user.phone_search_hmac = None
                user.phone_enc = None
                user.phone_last4 = None
                changed.append("phone")
        else:
            number = try_normalize_bd_phone(raw)
            if number is None:
                raise ValidationError(
                    "Use a Bangladeshi mobile number, e.g. 01712345678",
                    details={"field": "phone", "reason": "format"},
                    message_bn="বাংলাদেশি মোবাইল নম্বর দিন, যেমন 01712345678",
                )
            phone_hmac = get_hasher(settings).phone_search_hash(number.e164)
            if phone_hmac != user.phone_search_hmac:
                taken = await db.scalar(
                    sa.select(User.id).where(
                        User.phone_search_hmac == phone_hmac, User.id != user.id
                    )
                )
                if taken is not None:
                    raise ConflictError(
                        "This number is on another ecomsbd account",
                        details={"field": "phone", "reason": "taken"},
                        message_bn="এই নম্বরটি অন্য একটি ecomsbd অ্যাকাউন্টে আছে",
                    )
                user.phone_search_hmac = phone_hmac
                user.phone_enc = get_vault(settings).encrypt(
                    number.e164, context=USER_PHONE_CONTEXT
                )
                user.phone_last4 = number.last4
                changed.append("phone")
    if changed:
        await db.flush()
        await record_audit(
            db,
            AuditAction.USER_PROFILE_CHANGED,
            entity_type="user",
            entity_id=user.id,
            context={"fields": changed},
        )
    return ProfileResponse(display_name=user.display_name, masked_phone=user.masked_phone)


# --------------------------------------------------------------------------- #
# Devices and sessions (master spec section 89)
# --------------------------------------------------------------------------- #


class DeviceResponse(BaseModel):
    id: uuid.UUID
    platform: str
    app_version: str | None
    os_version: str | None
    model: str | None
    last_seen_at: datetime
    created_at: datetime
    revoked: bool
    #: True for the device making this request, so the UI can say "this device"
    #: instead of inviting the seller to lock themselves out by accident.
    is_current: bool
    #: Whether a push token is registered. Never the token itself.
    push_enabled: bool


class SessionSummaryResponse(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID | None
    created_at: datetime
    last_seen_at: datetime
    is_current: bool


@account_router.get("/devices", response_model=list[DeviceResponse], summary="Signed-in devices")
async def list_devices(principal: CurrentPrincipal, db: DbSession) -> list[DeviceResponse]:
    devices = (
        (
            await db.execute(
                sa.select(Device)
                .where(Device.user_id == principal.user_id)
                .order_by(Device.last_seen_at.desc())
            )
        )
        .scalars()
        .all()
    )
    current_device_id = principal.session.device_id
    return [
        DeviceResponse(
            id=device.id,
            platform=device.platform,
            app_version=device.app_version,
            os_version=device.os_version,
            model=device.model,
            last_seen_at=device.last_seen_at,
            created_at=device.created_at,
            revoked=device.revoked_at is not None,
            is_current=device.id == current_device_id,
            push_enabled=bool(device.push_token),
        )
        for device in devices
    ]


@account_router.get(
    "/sessions", response_model=list[SessionSummaryResponse], summary="Active sessions"
)
async def list_sessions(principal: CurrentPrincipal, db: DbSession) -> list[SessionSummaryResponse]:
    sessions = (
        (
            await db.execute(
                sa.select(AuthSession)
                .where(
                    AuthSession.user_id == principal.user_id,
                    AuthSession.revoked_at.is_(None),
                )
                .order_by(AuthSession.last_seen_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        SessionSummaryResponse(
            id=row.id,
            device_id=row.device_id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            is_current=row.id == principal.session_id,
        )
        for row in sessions
    ]


@account_router.post(
    "/devices/{device_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign a device out",
)
async def revoke_device(
    device_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
) -> None:
    """Revoke one device and every session on it.

    A device the caller does not own is a 404, not a 403: confirming that a
    device id exists is itself information.
    """
    device = (
        await db.execute(
            sa.select(Device).where(Device.id == device_id, Device.user_id == principal.user_id)
        )
    ).scalar_one_or_none()
    if device is None:
        raise NotFoundError("No such device")

    now = utc_now()
    device.revoked_at = now
    # The push token goes with the device. A signed-out phone must stop
    # receiving a shop's money alerts.
    device.push_token = None

    sessions = (
        (
            await db.execute(
                sa.select(AuthSession).where(
                    AuthSession.device_id == device_id,
                    AuthSession.revoked_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    for session_row in sessions:
        session_row.revoked_at = now
        session_row.revoked_reason = str(RevocationReason.USER_LOGOUT)

    await db.flush()
    await record_audit(
        db,
        AuditAction.DEVICE_REVOKED,
        entity_type="device",
        entity_id=device_id,
        context={"sessions_revoked": len(sessions), "platform": device.platform},
        tenant_id=principal.tenant_id,
    )


@account_router.post(
    "/logout-others",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out every other device",
)
async def logout_others(principal: CurrentPrincipal, db: DbSession) -> None:
    """Revoke every session except this one.

    The obvious control for "I lost my phone", and the reason it excludes the
    current session: a seller doing this from their working device should not
    have to sign back in.
    """
    now = utc_now()
    sessions = (
        (
            await db.execute(
                sa.select(AuthSession).where(
                    AuthSession.user_id == principal.user_id,
                    AuthSession.id != principal.session_id,
                    AuthSession.revoked_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    for session_row in sessions:
        session_row.revoked_at = now
        session_row.revoked_reason = str(RevocationReason.LOGOUT_ALL)

    await db.flush()
    await record_audit(
        db,
        AuditAction.SESSION_REVOKED,
        entity_type="user",
        entity_id=principal.user_id,
        context={"revoked": len(sessions), "scope": "others"},
        tenant_id=principal.tenant_id,
    )


# --------------------------------------------------------------------------- #
# Notification preferences (master spec section 95)
# --------------------------------------------------------------------------- #


class NotificationPreferenceResponse(BaseModel):
    push_enabled: bool
    sms_enabled: bool
    muted_kinds: list[str]
    #: Categories this member switched off: neither pushed nor listed.
    muted_categories: list[str]
    #: A creator's single switches (:class:`app.notifications.topics.Topic`): off means no
    #: push; ``topics`` is empty in a shop.
    muted_topics: list[str]
    topics: list[str]
    #: The categories this member's role receives at all, in display order.
    #: The client offers a switch for these and no others.
    categories: list[str]
    routine_tracking_push: bool
    quiet_hours_start: int | None
    quiet_hours_end: int | None
    #: Whether a transport exists at all in this deployment. The client shows
    #: "not available yet" rather than a switch that changes nothing.
    push_transport_available: bool
    sms_transport_available: bool


class NotificationPreferenceUpdate(BaseModel):
    push_enabled: bool | None = None
    sms_enabled: bool | None = None
    muted_kinds: list[str] | None = None
    muted_categories: list[str] | None = None
    muted_topics: list[str] | None = Field(default=None, max_length=20)
    routine_tracking_push: bool | None = None
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)


def _categories_for(principal: TenantPrincipal, *, market: bool = False) -> list[str]:
    """Categories whose audience this member's role carries.

    ``MARKET`` only where the market exists (a creator workspace, or a shop
    with ``market_enabled``): a shop with the flag off sees no change (G-M0).
    """
    from app.notifications.models import NotificationCategory
    from app.notifications.rules import CATEGORY_AUDIENCE

    return [
        str(category)
        for category in NotificationCategory
        if category is not NotificationCategory.SUMMARY
        and (market or category is not NotificationCategory.MARKET)
        and principal.can(CATEGORY_AUDIENCE[category])
    ]


async def _market_visible(db: DbSession, principal: TenantPrincipal) -> bool:
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.tenants.models import TenantKind

    if principal.tenant_kind == str(TenantKind.CREATOR):
        return True
    return await FeatureFlagService(db).is_enabled(
        FlagKey.MARKET_ENABLED, tenant_id=principal.require_tenant()
    )


def _preference_response(
    preference: NotificationPreference,
    settings: Any,
    principal: TenantPrincipal,
    *,
    market: bool = False,
) -> NotificationPreferenceResponse:
    from app.notifications.topics import Topic, topics_in
    from app.tenants.models import TenantKind

    return NotificationPreferenceResponse(
        push_enabled=preference.push_enabled,
        sms_enabled=preference.sms_enabled,
        muted_kinds=[k for k in preference.muted_kinds or [] if ":" not in k],
        muted_categories=list(preference.muted_categories or []),
        muted_topics=topics_in(preference.muted_kinds),
        topics=[str(topic) for topic in Topic]
        if principal.tenant_kind == str(TenantKind.CREATOR)
        else [],
        categories=_categories_for(principal, market=market),
        routine_tracking_push=preference.routine_tracking_push,
        quiet_hours_start=preference.quiet_hours_start,
        quiet_hours_end=preference.quiet_hours_end,
        push_transport_available=build_push_transport(settings).is_configured,
        sms_transport_available=build_sms_transport(settings).is_configured,
    )


async def _dispatcher(db: DbSession, settings: Any) -> NotificationDispatcher:
    return NotificationDispatcher(
        db,
        settings=settings,
        push=build_push_transport(settings),
        sms=build_sms_transport(settings),
    )


@account_router.get(
    "/notification-preferences",
    response_model=NotificationPreferenceResponse,
    summary="Notification preferences",
)
async def get_notification_preferences(
    principal: TenantPrincipal, db: DbSession, settings: SettingsDep
) -> NotificationPreferenceResponse:
    from app.notifications.delivery import effective_preference

    tenant_id = principal.require_tenant()
    preference = await effective_preference(db, tenant_id, principal.user_id)
    if preference is None:
        preference = await (await _dispatcher(db, settings)).preferences(tenant_id)
    return _preference_response(
        preference, settings, principal, market=await _market_visible(db, principal)
    )


@account_router.patch(
    "/notification-preferences",
    response_model=NotificationPreferenceResponse,
    summary="Change notification preferences",
)
async def update_notification_preferences(
    payload: NotificationPreferenceUpdate,
    principal: TenantPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> NotificationPreferenceResponse:
    """Section 95's opt-out, server-side, for the caller alone.

    Writes the caller's own preference row (seeded from the shop default the
    first time); there is no way to address another member's. A muted kind is
    refused push delivery; a muted category is also hidden from the caller's
    centre — both enforced by the server, not by the app.
    """
    from app.notifications.topics import merge

    dispatcher = await _dispatcher(db, settings)
    preference = await dispatcher.preferences(principal.require_tenant(), user_id=principal.user_id)

    if payload.push_enabled is not None:
        preference.push_enabled = payload.push_enabled
    if payload.sms_enabled is not None:
        preference.sms_enabled = payload.sms_enabled
    if payload.routine_tracking_push is not None:
        preference.routine_tracking_push = payload.routine_tracking_push
    if payload.muted_kinds is not None:
        # Unknown kinds are dropped rather than stored: a typo would otherwise
        # sit in the row forever muting nothing.
        known = {str(kind) for kind in NotificationKind}
        preference.muted_kinds = merge(
            preference.muted_kinds, kinds=[k for k in payload.muted_kinds if k in known]
        )
    if payload.muted_topics is not None:
        preference.muted_kinds = merge(preference.muted_kinds, topics=payload.muted_topics)
    if payload.muted_categories is not None:
        from app.notifications.models import NotificationCategory

        categories = {str(category) for category in NotificationCategory}
        preference.muted_categories = sorted(
            {c for c in payload.muted_categories if c in categories}
        )
    if payload.quiet_hours_start is not None:
        preference.quiet_hours_start = payload.quiet_hours_start
    if payload.quiet_hours_end is not None:
        preference.quiet_hours_end = payload.quiet_hours_end

    await db.flush()
    return _preference_response(
        preference, settings, principal, market=await _market_visible(db, principal)
    )


# --------------------------------------------------------------------------- #
# Privacy and deletion (master spec section 100)
# --------------------------------------------------------------------------- #


class PrivacyStatusResponse(BaseModel):
    """What the seller is told before they decide."""

    retention_note: str
    grace_days: int
    deletion_requested: bool
    scheduled_for: datetime | None
    anonymised_on_deletion: list[str]
    retained_after_deletion: list[str]


class DeleteAccountPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=400)
    #: Typed by the seller. A destructive, irreversible action gets a
    #: deliberate confirmation, not a checkbox.
    confirm: str = Field(min_length=1, max_length=200)
    #: A fresh Sign in with Apple authorization code, sent by the iOS app when
    #: the seller signed in with Apple, so their Apple tokens can be revoked.
    apple_authorization_code: str | None = Field(default=None, min_length=1, max_length=1000)


class DeletionRequestResponse(BaseModel):
    status: str
    scheduled_for: datetime
    grace_days: int
    retention_note: str


@account_router.get(
    "/privacy", response_model=PrivacyStatusResponse, summary="What deletion would do"
)
async def privacy_status(principal: TenantPrincipal, db: DbSession) -> PrivacyStatusResponse:
    from app.common.feature_flags import FeatureFlagService, FlagKey
    from app.privacy.market import ANONYMISED as MARKET_ANONYMISED
    from app.privacy.market import RETAINED as MARKET_RETAINED
    from app.tenants.models import TenantKind

    pending = await PrivacyService(db).pending_request(principal.require_tenant())
    creator = principal.tenant_kind == str(TenantKind.CREATOR)
    anonymised = (
        ["Your own name and contact number", "Device push tokens", "Workspace name"]
        if creator
        else [
            "Customer names, phone numbers and addresses",
            "Your own name and contact number",
            "Device push tokens",
            "Shop name",
        ]
    )
    retained = (
        []
        if creator
        else [
            "The financial ledger, in anonymised form",
            "COD receivables and payouts, in anonymised form",
            "Profit snapshots, in anonymised form",
        ]
    )
    if await _market_visible(db, principal):
        # V5 WP-M7.2: what happens to the marketplace side.
        anonymised += list(MARKET_ANONYMISED)
        retained += list(MARKET_RETAINED)
    if await FeatureFlagService(db).is_enabled(
        FlagKey.HIRE_ENABLED, tenant_id=principal.require_tenant()
    ):
        # V6 (spec §2.10.11): hires, social accounts, the channel profile.
        from app.privacy.hires import ANONYMISED as HIRE_ANONYMISED
        from app.privacy.hires import RETAINED as HIRE_RETAINED

        anonymised += list(HIRE_ANONYMISED)
        retained += list(HIRE_RETAINED)
    retained.append("The audit record of the deletion itself")
    return PrivacyStatusResponse(
        retention_note=RETENTION_NOTE,
        grace_days=DELETION_GRACE_DAYS,
        deletion_requested=pending is not None,
        scheduled_for=pending.scheduled_for if pending else None,
        anonymised_on_deletion=anonymised,
        retained_after_deletion=retained,
    )


@account_router.post(
    "/delete",
    response_model=DeletionRequestResponse,
    summary="Request account deletion",
    dependencies=[Depends(require_permission(Permission.SETTINGS_MANAGE))],
)
async def request_deletion(
    payload: DeleteAccountPayload,
    principal: TenantPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> DeletionRequestResponse:
    """Schedule deletion after a cooling-off period.

    Ownership is re-verified against the membership table inside the service —
    the token's role claim is not enough for the one irreversible action in the
    product.

    A seller who signed in with Apple also has their Apple tokens revoked, once
    the request is accepted (App Store Review Guideline 5.1.1(v)). That is best
    effort and audited: Apple being unreachable does not block the deletion.
    """
    tenant_id = principal.require_tenant()
    request = await PrivacyService(db).request_deletion(
        tenant_id=tenant_id,
        user_id=principal.user_id,
        reason=payload.reason,
    )
    if payload.apple_authorization_code:
        outcome = await revoke_apple_authorization(payload.apple_authorization_code, settings)
        await record_audit(
            db,
            AuditAction.APPLE_AUTHORIZATION_REVOKED,
            entity_type="user",
            entity_id=principal.user_id,
            context={"outcome": str(outcome)},
            tenant_id=tenant_id,
        )
    return DeletionRequestResponse(
        status=request.status,
        scheduled_for=request.scheduled_for,
        grace_days=DELETION_GRACE_DAYS,
        retention_note=RETENTION_NOTE,
    )


@account_router.post(
    "/delete/cancel",
    response_model=DeletionRequestResponse,
    summary="Cancel a scheduled deletion",
    dependencies=[Depends(require_permission(Permission.SETTINGS_MANAGE))],
)
async def cancel_deletion(principal: TenantPrincipal, db: DbSession) -> DeletionRequestResponse:
    request = await PrivacyService(db).cancel_deletion(
        tenant_id=principal.require_tenant(), user_id=principal.user_id
    )
    return DeletionRequestResponse(
        status=request.status,
        scheduled_for=request.scheduled_for,
        grace_days=DELETION_GRACE_DAYS,
        retention_note=RETENTION_NOTE,
    )


# --------------------------------------------------------------------------- #
# Exports (master spec section 99)
# --------------------------------------------------------------------------- #


class ExportRequestPayload(BaseModel):
    kind: ExportKind
    since: date | None = None
    until: date | None = None


class ExportJobResponse(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    row_count: int
    byte_size: int
    filename: str | None
    created_at: datetime
    expires_at: datetime | None
    downloaded_at: datetime | None
    #: Present only in the creation response. Stored hashed thereafter.
    download_token: str | None = None


@export_router.get("", response_model=list[ExportJobResponse], summary="Recent exports")
async def list_exports(
    principal: TenantPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[ExportJobResponse]:
    rows = (
        (
            await db.execute(
                sa.select(ExportJob)
                .where(ExportJob.tenant_id == principal.require_tenant())
                .order_by(ExportJob.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return [_to_export_response(row) for row in rows]


@export_router.post(
    "",
    response_model=ExportJobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Export a dataset",
)
async def create_export(
    payload: ExportRequestPayload,
    principal: TenantPrincipal,
    db: DbSession,
    settings: SettingsDep,
    entitlements: EntitlementsDep,
) -> ExportJobResponse:
    """Build an export and return its one-time download token.

    The permission depends on *what* is being exported: section 88 makes
    exporting customer data Owner-only, while an orders or products export is
    available to anyone with the general export permission. Checking it here
    rather than on the route is what lets one endpoint serve both.
    """
    required = permission_for(payload.kind)
    if not principal.can(required):
        raise ForbiddenError(
            f"Your role does not allow {required}",
            details={"required": str(required), "kind": str(payload.kind)},
        )

    service = ExportService(
        db, settings=settings, hasher=get_hasher(settings), entitlements=entitlements
    )
    result = await service.request(
        tenant_id=principal.require_tenant(),
        kind=payload.kind,
        user_id=principal.user_id,
        since=payload.since,
        until=payload.until,
    )
    response = _to_export_response(result.job)
    response.download_token = result.download_token
    return response


@export_router.get(
    "/{export_id}/download", summary="Download a ready export", response_class=Response
)
async def download_export(
    export_id: uuid.UUID,
    token: Annotated[str, Query(min_length=8, max_length=200)],
    principal: TenantPrincipal,
    db: DbSession,
    settings: SettingsDep,
) -> Response:
    """Serve the file.

    Both the session and the token are required. A forwarded link is useless
    without the seller's own sign-in, and a stolen session cannot enumerate
    exports it was never given a token for.
    """
    service = ExportService(db, settings=settings, hasher=get_hasher(settings))
    job, content = await service.download(
        tenant_id=principal.require_tenant(), job_id=export_id, token=token
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{job.filename or "export.csv"}"',
            # Never cached: it is one seller's business data behind a token.
            "Cache-Control": "no-store, private",
        },
    )


def _to_export_response(job: ExportJob) -> ExportJobResponse:
    return ExportJobResponse(
        id=job.id,
        kind=job.kind,
        status=job.status,
        row_count=job.row_count,
        byte_size=job.byte_size,
        filename=job.filename,
        created_at=job.created_at,
        expires_at=job.expires_at,
        downloaded_at=job.downloaded_at,
    )


__all__ = ["account_router", "export_router"]
