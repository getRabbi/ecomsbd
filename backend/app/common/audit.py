"""Append-only audit log.

Master spec sections 44, 47, 103 and 134: every sensitive or destructive action
records who did it, to what, and why. Manual financial corrections additionally
require a reason code and a note before they are accepted.

The table is append-only by contract: there is no update or delete path in the
application, and the writer helper is the only supported way in.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utc_now
from app.core.context import ActorType, current_context
from app.core.ids import new_id
from app.core.redaction import redact_value
from app.db.base import Base
from app.db.types import GUID, JSONColumn, TZDateTime

__all__ = ["AuditAction", "AuditLog", "record_audit"]


class AuditAction(StrEnum):
    """Audited action names.

    Values are stored, so they are append-only too: renaming one would rewrite
    the meaning of historical rows.
    """

    # Authentication
    OTP_REQUESTED = "auth.otp_requested"
    OTP_VERIFIED = "auth.otp_verified"
    OTP_FAILED = "auth.otp_failed"
    SESSION_CREATED = "auth.session_created"
    SESSION_REFRESHED = "auth.session_refreshed"
    SESSION_REVOKED = "auth.session_revoked"
    REFRESH_TOKEN_REUSE_DETECTED = "auth.refresh_token_reuse_detected"
    USER_REGISTERED = "auth.user_registered"
    PASSWORD_LOGIN_FAILED = "auth.password_login_failed"
    PASSWORD_CHANGED = "auth.password_changed"
    #: Q-1 F5: the user changed their own name or contact phone in Settings.
    USER_PROFILE_CHANGED = "auth.user_profile_changed"
    PASSWORD_RESET_REQUESTED = "auth.password_reset_requested"
    PASSWORD_RESET_COMPLETED = "auth.password_reset_completed"
    EMAIL_VERIFICATION_SENT = "auth.email_verification_sent"
    EMAIL_DELIVERY_FAILED = "auth.email_delivery_failed"
    EMAIL_VERIFIED = "auth.email_verified"
    PROVIDER_SIGN_IN = "auth.provider_sign_in"
    IDENTITY_LINKED = "auth.identity_linked"
    #: A link was possible by email but refused. Worth a row of its own: a run
    #: of these against one address is what an account-takeover attempt looks
    #: like from the inside.
    IDENTITY_LINK_REFUSED = "auth.identity_link_refused"
    #: A verification or reset token presented after it was already used.
    AUTH_TOKEN_REPLAY_BLOCKED = "auth.token_replay_blocked"

    # Tenancy
    TENANT_CREATED = "tenant.created"
    TENANT_UPDATED = "tenant.updated"
    DELIVERY_RULES_UPDATED = "delivery_rules.updated"
    #: Launch run 14: the shop switched the SMS confirm link on or off.
    SMS_SETTINGS_UPDATED = "sms.settings_updated"
    #: Operator task 2026-11-29: the shop set or cleared its customer contact
    #: number (the context says which, never the number).
    SHOP_CONTACT_UPDATED = "shop.contact_updated"
    #: Launch run 19: the shop turned one of its own opt-in switches on or off
    #: (Settings → Features; the context names the switch).
    SHOP_SWITCH_UPDATED = "shop.switch_updated"
    #: Launch run 19: a member sent feedback (the context has the reference,
    #: never the text).
    FEEDBACK_SENT = "feedback.sent"
    #: Operator task 2026-11-29: a call was handed to a shop's contact number
    #: (press 3, or an inbound call to a platform number).
    VOICE_CALL_ROUTED = "voice.call_routed"
    #: V4 WP1.2: the seller changed which apps a linked phone reads.
    INTAKE_SETTINGS_UPDATED = "intake.settings_updated"
    TENANT_MEMBER_ADDED = "tenant.member_added"
    TENANT_MEMBER_ROLE_CHANGED = "tenant.member_role_changed"
    #: An offer of membership was sent. Distinct from MEMBER_ADDED, which is
    #: when someone actually joined: "we invited them" and "they joined" are
    #: different events and an owner asks about both.
    TENANT_MEMBER_INVITED = "tenant.member_invited"
    TENANT_INVITATION_REVOKED = "tenant.invitation_revoked"
    TENANT_MEMBER_REMOVED = "tenant.member_removed"

    # Security
    CROSS_TENANT_ACCESS_BLOCKED = "security.cross_tenant_access_blocked"
    RATE_LIMIT_TRIPPED = "security.rate_limit_tripped"

    # Entitlements and flags
    ENTITLEMENT_DENIED = "billing.entitlement_denied"
    FEATURE_FLAG_CHANGED = "ops.feature_flag_changed"

    # Commerce core (phase B)
    PRODUCT_CREATED = "product.created"
    PRODUCT_UPDATED = "product.updated"
    STOCK_ADJUSTED = "inventory.stock_adjusted"
    STOCK_RECALCULATED = "inventory.stock_recalculated"
    CUSTOMER_CREATED = "customer.created"
    CUSTOMER_UPDATED = "customer.updated"
    CUSTOMER_BLOCKED = "customer.blocked"
    ORDER_CREATED = "order.created"
    ORDER_UPDATED = "order.updated"
    ORDER_STATUS_CHANGED = "order.status_changed"
    ORDER_CANCELLED = "order.cancelled"
    ORDER_DUPLICATE_WARNED = "order.duplicate_warned"
    IMPORT_CREATED = "import.created"
    IMPORT_COMMITTED = "import.committed"
    SYNC_MUTATION_APPLIED = "sync.mutation_applied"
    SYNC_CONFLICT_DETECTED = "sync.conflict_detected"

    # Money core (phase D)
    CONSIGNMENT_DISPATCHED = "consignment.dispatched"
    CONSIGNMENT_STATUS_CHANGED = "consignment.status_changed"
    RECEIVABLE_WRITTEN_OFF = "money.receivable_written_off"
    RECEIVABLE_DISPUTED = "money.receivable_disputed"
    PAYOUT_RECORDED = "money.payout_recorded"
    PAYOUT_IMPORTED = "money.payout_imported"
    PAYOUT_RECONCILED = "money.payout_reconciled"
    RECONCILIATION_CASE_OPENED = "money.case_opened"
    RECONCILIATION_CASE_RESOLVED = "money.case_resolved"

    # Profit and alerts (phase E)
    CHARGE_SUPERSEDED = "profit.charge_superseded"
    PROFIT_SNAPSHOT_REVISED = "profit.snapshot_revised"
    EXPENSE_RECORDED = "profit.expense_recorded"
    EXPENSE_ALLOCATED = "profit.expense_allocated"
    NOTIFICATION_SENT = "alerts.notification_sent"

    # Billing and subscriptions (phase F)
    BILLING_PURCHASE_VERIFIED = "billing.purchase_verified"
    BILLING_PURCHASE_REFUSED = "billing.purchase_refused"
    BILLING_REPLAY_BLOCKED = "billing.replay_blocked"
    #: Google Play refunded a credit pack; the context says what was taken back.
    BILLING_PACK_REFUNDED = "billing.pack_refunded"
    BILLING_CHECKOUT_STARTED = "billing.checkout_started"
    BILLING_WEBHOOK_RECEIVED = "billing.webhook_received"
    BILLING_WEBHOOK_REJECTED = "billing.webhook_rejected"
    BILLING_MANUAL_GRANT = "billing.manual_grant"
    #: V4 WP2.5: a seller's bKash / Nagad TrxID, and the operator's review of it.
    BILLING_MANUAL_PAYMENT_SUBMITTED = "billing.manual_payment_submitted"
    BILLING_MANUAL_PAYMENT_APPROVED = "billing.manual_payment_approved"
    BILLING_MANUAL_PAYMENT_REJECTED = "billing.manual_payment_rejected"
    #: EPS online payments. Together these are a payment's timeline in the staff panel.
    ONLINE_PAYMENT_STARTED = "billing.online_payment_started"
    ONLINE_PAYMENT_NOT_STARTED = "billing.online_payment_not_started"
    ONLINE_PAYMENT_PAID = "billing.online_payment_paid"
    ONLINE_PAYMENT_REVIEW = "billing.online_payment_review"
    ONLINE_PAYMENT_EXPIRED = "billing.online_payment_expired"
    ONLINE_PAYMENT_CHECKED = "billing.online_payment_checked"
    ONLINE_PAYMENT_REFUND_REQUESTED = "billing.online_payment_refund_requested"
    ONLINE_PAYMENT_REFUNDED = "billing.online_payment_refunded"
    #: Creators' withdrawals that staff send by hand (app.market_ledger.payout_desk).
    ADMIN_PAYOUT_NUMBER_SHOWN = "admin.payout_number_shown"
    ADMIN_PAYOUT_SENT = "admin.payout_sent"
    ADMIN_PAYOUT_SENT_BACK = "admin.payout_sent_back"
    ADMIN_PAYOUTS_PAUSED = "admin.payouts_paused"
    ADMIN_PAYOUTS_RESUMED = "admin.payouts_resumed"
    ADMIN_PAYOUT_BALANCE_SET = "admin.payout_balance_set"
    ADMIN_PAYOUT_LIST_EXPORTED = "admin.payout_list_exported"
    ONLINE_PAYMENT_CLOSED = "billing.online_payment_closed"
    BILLING_RECONCILED = "billing.reconciled"
    SUBSCRIPTION_STATE_CHANGED = "billing.subscription_state_changed"
    SUBSCRIPTION_CANCELLED = "billing.subscription_cancelled"

    # Platform admin and support (phase F, sections 44, 102, 103)
    ADMIN_AUTHENTICATED = "admin.authenticated"
    ADMIN_ACCESS_DENIED = "admin.access_denied"
    ADMIN_TENANT_VIEWED = "admin.tenant_viewed"
    ADMIN_PII_REVEALED = "admin.pii_revealed"
    ADMIN_SUPPORT_BUNDLE_EXPORTED = "admin.support_bundle_exported"
    #: A per-operator platform_admins token created (``python -m app.admin.issue_token``).
    #: Carries the label and role, never the token.
    ADMIN_TOKEN_ISSUED = "admin.token_issued"
    #: Someone was let into the staff panel, changed there, or put out.
    ADMIN_PERSON_ADDED = "admin.person_added"
    ADMIN_PERSON_CHANGED = "admin.person_changed"
    ADMIN_PERSON_REVOKED = "admin.person_revoked"
    SUPPORT_CASE_OPENED = "support.case_opened"
    SUPPORT_CASE_UPDATED = "support.case_updated"

    # Privacy, exports and sessions (phase F, sections 99, 100)
    EXPORT_REQUESTED = "data.export_requested"
    EXPORT_DOWNLOADED = "data.export_downloaded"
    EXPORT_FAILED = "data.export_failed"
    ACCOUNT_DELETION_REQUESTED = "privacy.account_deletion_requested"
    ACCOUNT_DELETION_CANCELLED = "privacy.account_deletion_cancelled"
    ACCOUNT_DELETION_EXECUTED = "privacy.account_deletion_executed"
    #: Sign in with Apple tokens revoked (or not) when deletion was requested.
    APPLE_AUTHORIZATION_REVOKED = "privacy.apple_authorization_revoked"
    DEVICE_REVOKED = "auth.device_revoked"

    # Operations (phase F, sections 45, 49)
    PROVIDER_HEALTH_CHANGED = "ops.provider_health_changed"
    NOTIFICATION_DISPATCH_FAILED = "ops.notification_dispatch_failed"

    # Courier integration (phase C)
    COURIER_CREDENTIAL_SAVED = "courier.credential_saved"
    COURIER_CREDENTIAL_REVOKED = "courier.credential_revoked"
    ORDER_BOOKED = "courier.order_booked"
    #: A create whose outcome is unknown. Audited separately from a booking
    #: because it is the state an incident review starts from.
    BOOKING_UNKNOWN_RECORDED = "courier.booking_unknown"
    BOOKING_RECOVERED = "courier.booking_recovered"
    #: A person decided what an unresolvable ambiguous booking meant. The only
    #: way out of manual review, and it records who and why.
    BOOKING_MANUAL_RESOLUTION = "courier.booking_manual_resolution"
    COURIER_RETURN_REQUESTED = "courier.return_requested"
    COURIER_PAYMENT_IMPORTED = "courier.payment_imported"
    COURIER_WEBHOOK_RECEIVED = "courier.webhook_received"
    MANUAL_FINANCIAL_CORRECTION = "money.manual_correction"
    RECONCILIATION_MANUAL_MATCH = "money.manual_match"
    RECONCILIATION_UNMATCHED = "money.unmatched"
    RECONCILIATION_CHARGES_ACCEPTED = "money.charges_accepted"
    RECONCILIATION_CASE_NOTE = "money.case_note"
    RECONCILIATION_CASE_REOPENED = "money.case_reopened"
    DATA_EXPORTED = "data.exported"
    PHONE_REVEALED = "privacy.phone_revealed"
    #: V4 WP0.5: invoices/labels printed (kind, size, count, masked; no phones).
    DOCUMENTS_PRINTED = "privacy.documents_printed"
    ADMIN_REPAIR_ACTION = "admin.repair_action"
    #: V4 WP1.2: an intake rule set version published (inactive) or activated.
    ADMIN_INTAKE_RULES_CREATED = "admin.intake_rules_created"
    ADMIN_INTAKE_RULES_ACTIVATED = "admin.intake_rules_activated"
    #: V4 WP3.1: the platform's voice provider account connected, rotated or switched.
    ADMIN_VOICE_PROVIDER_UPDATED = "admin.voice_provider_updated"
    #: V4 WP7.1: the platform SMS gateway account connected, rotated or switched.
    ADMIN_SMS_PROVIDER_UPDATED = "admin.sms_provider_updated"
    #: V4 WP3.3: the operator uploaded a shop's intro recording.
    ADMIN_VOICE_INTRO_UPLOADED = "admin.voice_intro_uploaded"
    #: V4 WP3.4: the operator granted a shop a voice call pack.
    ADMIN_VOICE_PACK_GRANTED = "admin.voice_pack_granted"
    #: V5 WP-M1.2: a held marketplace listing approved or rejected.
    ADMIN_MARKET_LISTING_DECIDED = "admin.market_listing_decided"
    #: Staff took a live or paused listing down.
    ADMIN_MARKET_LISTING_TAKEN_DOWN = "admin.market_listing_taken_down"
    #: Staff kept, hid the text of, removed or restored a review.
    ADMIN_MARKET_REVIEW_DECIDED = "admin.market_review_decided"
    #: Staff kept or removed a Today card.
    ADMIN_MARKET_TODAY_DECIDED = "admin.market_today_decided"
    #: Staff kept or removed a creator's intro video.
    ADMIN_MARKET_INTRO_DECIDED = "admin.market_intro_decided"
    ADMIN_HIRE_CAMPAIGN_DECIDED = "admin.hire_campaign_decided"
    #: V6 WP-H3.3: support decided a view-integrity flag on a hire's post.
    ADMIN_METRIC_FLAG_DECIDED = "admin.metric_flag_decided"
    # V5 WP-M3.1 / M3.4: support revoked an attribution; decided an integrity hold.
    ADMIN_MARKET_ATTRIBUTION_REVOKED = "admin.market_attribution_revoked"
    ADMIN_MARKET_INTEGRITY_DECIDED = "admin.market_integrity_decided"
    #: V5 WP-M4.4: support opened a dispute for a party, or decided one.
    ADMIN_MARKET_DISPUTE_OPENED = "admin.market_dispute_opened"
    ADMIN_MARKET_DISPUTE_RESOLVED = "admin.market_dispute_resolved"
    #: Seller final, D17: a shop opened a creator's full payout number to pay them.
    MARKET_PAYOUT_NUMBER_VIEWED = "market.payout_number_viewed"
    #: V5 WP-M4.2/M4.3: support changed a seller's settlement mode.
    ADMIN_MARKET_SETTLEMENT_MODE = "admin.market_settlement_mode"
    #: Fees P2: the Pricing Book's draft was started or edited; a version published.
    ADMIN_PRICING_DRAFTED = "admin.pricing_drafted"
    ADMIN_PRICING_PUBLISHED = "admin.pricing_published"
    #: The bKash / Nagad numbers sellers send money to were changed (numbers masked).
    ADMIN_PAYMENT_ACCOUNTS_SET = "admin.payment_accounts_set"
    #: Fees P4: a promotion was written, started or stopped; its codes were made; a held
    #: use was cleared or refused.
    ADMIN_SMS_PACK_GRANTED = "admin.sms_pack_granted"
    ADMIN_PROMOTION_SAVED = "admin.promotion_saved"
    ADMIN_PROMOTION_MOVED = "admin.promotion_moved"
    ADMIN_PROMOTION_CODES = "admin.promotion_codes"
    ADMIN_PROMOTION_REVIEWED = "admin.promotion_reviewed"
    #: V5 WP-M1.1: support recorded a creator channel's reviewed follower count.
    ADMIN_MARKET_CHANNEL_VERIFIED = "admin.market_channel_verified"
    #: V5 WP-M5.6: support promoted, rolled back or retired a ranker head.
    ADMIN_DISCOVERY_MODEL_MOVED = "admin.discovery_model_moved"
    #: Pilot prep: support approved or declined an early-access request.
    ADMIN_EARLY_ACCESS_DECIDED = "admin.early_access_decided"
    #: Pilot prep: support marked a workspace as a test account (or unmarked it).
    ADMIN_TENANT_TEST_MARKED = "admin.tenant_test_marked"
    #: Staff panel: a shop or a person was blocked, or let back in; a shop was looked up by
    #: a member's e-mail address; a case got an answer or a note.
    ADMIN_TENANT_BLOCKED = "admin.tenant_blocked"
    #: Staff moved a shop to a cheaper plan, or to Free.
    ADMIN_PLAN_LOWERED = "admin.plan_lowered"
    ADMIN_TENANT_UNBLOCKED = "admin.tenant_unblocked"
    ADMIN_USER_BLOCKED = "admin.user_blocked"
    ADMIN_USER_UNBLOCKED = "admin.user_unblocked"
    ADMIN_SEARCHED_BY_EMAIL = "admin.searched_by_email"
    SUPPORT_CASE_REPLIED = "support.case_replied"
    SUPPORT_CASE_NOTED = "support.case_noted"
    #: WP "Two personas": support approved or declined a workspace's network access.
    ADMIN_NETWORK_ACCESS_DECIDED = "admin.network_access_decided"
    #: V5 WP-M5.6: support created, started or stopped a discovery experiment.
    ADMIN_DISCOVERY_EXPERIMENT_CHANGED = "admin.discovery_experiment_changed"
    #: V4 WP3.3: a shop intro made by TTS, turned on (confirmation calls start
    #: playing it) or turned off by the seller.
    VOICE_INTRO_CREATED = "voice.intro_created"
    VOICE_INTRO_TURNED_ON = "voice.intro_turned_on"
    VOICE_INTRO_TURNED_OFF = "voice.intro_turned_off"

    # Integrations Hub (V3.1)
    INTEGRATION_CREATED = "integration.created"
    INTEGRATION_CONNECTED = "integration.connected"
    INTEGRATION_RECONNECTED = "integration.reconnected"
    INTEGRATION_DISCONNECTED = "integration.disconnected"
    #: V4 WP1.1: a phone or extension linked (key last 4 only).
    DEVICE_LINKED = "integration.device_linked"
    INTEGRATION_CONFIGURED = "integration.configured"
    INTEGRATION_KEY_ROTATED = "integration.key_rotated"
    INTEGRATION_SYNC_STARTED = "integration.sync_started"
    INTEGRATION_EVENT_RETRIED = "integration.event_retried"

    # Chat-to-order
    CHAT_ORDER_CONFIRMED = "chat_order.confirmed"
    CHAT_ORDER_IGNORED = "chat_order.ignored"

    # V4 customer confirmation (WP2.1)
    CONFIRMATION_REQUESTED = "confirmation.requested"
    CONFIRMATION_STATE_CHANGED = "confirmation.state_changed"
    #: WP2.3: the seller dialed from the call queue (quiet-hours override noted).
    CONFIRMATION_CALL_STARTED = "confirmation.call_started"
    #: Run 23: "Auto call now" handed a review row to the IVR.
    CONFIRMATION_AUTO_CALL_REQUESTED = "confirmation.auto_call_requested"

    # V4 Autopilot (Phase 4): the shop's switch, consent and "Pause 1 hour".
    AUTOPILOT_UPDATED = "autopilot.updated"
    AUTOPILOT_PAUSED = "autopilot.paused"
    AUTOPILOT_RESUMED = "autopilot.resumed"

    # V4 WP7.4 referrals: a shop joined with a code; the referral was
    # rewarded (or made void). The grants themselves are billing.manual_grant.
    REFERRAL_APPLIED = "referral.applied"
    REFERRAL_REWARDED = "referral.rewarded"

    # Inventory + procurement (V3.5)
    SUPPLIER_SAVED = "procurement.supplier_saved"
    PURCHASE_ORDER_SAVED = "procurement.po_saved"
    PURCHASE_ORDER_ORDERED = "procurement.po_ordered"
    PURCHASE_ORDER_CANCELLED = "procurement.po_cancelled"
    GOODS_RECEIVED = "procurement.goods_received"
    GOODS_OVER_RECEIVED = "procurement.goods_over_received"
    SUPPLIER_PAYMENT_RECORDED = "procurement.supplier_payment"
    STOCK_TRANSFERRED = "inventory.stock_transferred"
    WAREHOUSE_SAVED = "inventory.warehouse_saved"

    # Messaging & campaigns (V3.3)
    CAMPAIGN_CREATED = "campaign.created"
    CAMPAIGN_UPDATED = "campaign.updated"
    CAMPAIGN_LAUNCHED = "campaign.launched"
    CAMPAIGN_PAUSED = "campaign.paused"
    CAMPAIGN_RESUMED = "campaign.resumed"
    CAMPAIGN_CANCELLED = "campaign.cancelled"

    # Automation Pro (V3.4)
    AUTOMATION_WORKFLOW_CREATED = "automation.workflow_created"
    AUTOMATION_WORKFLOW_CHANGED = "automation.workflow_changed"
    AUTOMATION_WORKFLOW_PUBLISHED = "automation.workflow_published"
    AUTOMATION_WORKFLOW_ENABLED = "automation.workflow_enabled"
    AUTOMATION_WORKFLOW_DISABLED = "automation.workflow_disabled"
    AUTOMATION_EXECUTION_RETRIED = "automation.execution_retried"
    AUTOMATION_EXECUTION_CANCELLED = "automation.execution_cancelled"
    AUTOMATION_TEST_RUN = "automation.test_run"

    # External risk providers (V3.7)
    RISK_PROVIDER_CONFIGURED = "risk_provider.configured"
    RISK_PROVIDER_ENABLED = "risk_provider.enabled"
    RISK_PROVIDER_DISABLED = "risk_provider.disabled"
    RISK_PROVIDER_TESTED = "risk_provider.tested"
    RISK_PROVIDER_REMOVED = "risk_provider.removed"
    EXTERNAL_RISK_LOOKUP = "external_risk.lookup"

    # Developer platform (V3.8)
    API_KEY_CREATED = "developer.api_key_created"
    API_KEY_REVOKED = "developer.api_key_revoked"
    API_KEY_ROTATED = "developer.api_key_rotated"
    WEBHOOK_CREATED = "developer.webhook_created"
    WEBHOOK_UPDATED = "developer.webhook_updated"
    WEBHOOK_SECRET_ROTATED = "developer.webhook_secret_rotated"
    WEBHOOK_DELIVERY_RETRIED = "developer.webhook_retried"


class AuditLog(Base):
    """One audited action. Append-only."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        sa.Index("ix_audit_logs_tenant_created", "tenant_id", "created_at"),
        sa.Index("ix_audit_logs_entity", "entity_type", "entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=new_id)
    # Nullable: platform-level actions (admin, system jobs) have no tenant.
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)

    actor_type: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    actor_label: Mapped[str | None] = mapped_column(sa.String(200), nullable=True)

    action: Mapped[str] = mapped_column(sa.String(80), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(sa.String(80), nullable=True)

    #: Required for manual financial corrections (master spec section 134).
    reason: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: Redacted before storage; an audit row is not a place to leak a secret.
    context: Mapped[dict[str, Any]] = mapped_column(JSONColumn, nullable=False, default=dict)

    trace_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: Hashed, never the raw address, so the log is not a location dataset.
    client_ip_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, nullable=False, default=utc_now, index=True
    )


async def record_audit(
    session: AsyncSession,
    action: AuditAction | str,
    *,
    entity_type: str | None = None,
    entity_id: str | uuid.UUID | None = None,
    reason: str | None = None,
    context: dict[str, Any] | None = None,
    tenant_id: uuid.UUID | None = None,
    actor_type: ActorType | None = None,
    actor_id: uuid.UUID | None = None,
    client_ip_hash: str | None = None,
) -> AuditLog:
    """Append an audit entry inside the caller's transaction.

    Sharing the caller's transaction means an audited action and its audit row
    commit or roll back together: there is no "it happened but was not logged".
    """
    ctx = current_context()
    entry = AuditLog(
        tenant_id=tenant_id if tenant_id is not None else ctx.tenant_id,
        actor_type=str(actor_type or ctx.actor_type),
        actor_id=actor_id if actor_id is not None else ctx.user_id,
        action=str(action),
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=reason,
        context=redact_value(context or {}),
        trace_id=ctx.trace_id,
        request_id=ctx.request_id,
        client_ip_hash=client_ip_hash,
    )
    session.add(entry)
    return entry
