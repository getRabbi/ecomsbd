"""Model registry.

SQLAlchemy resolves relationship strings against classes that have actually been
imported. Importing one model module is therefore not enough — a relationship
pointing at an unimported class fails at first use, not at import.

Everything that maps a table is imported here, and application startup, Alembic
and the test suite all import this module rather than individual model files.
"""

from __future__ import annotations

import app.ai_usage.models
import app.analytics.network_models
import app.attribution.models
import app.automation.models
import app.autopilot.models
import app.chat_orders.models
import app.commissions.models
import app.confirmations.models
import app.creator_profiles.models
import app.creators.models
import app.credits.models
import app.delivery_rules.models
import app.device_links.models
import app.discovery.hire.models
import app.discovery.models
import app.disputes.models
import app.forecasting.models
import app.hire_campaigns.models
import app.hires.models
import app.intake.models
import app.integrations.models
import app.integrations.sync_models
import app.market.deal_models
import app.market.models
import app.market.sponsor_models
import app.market.today_models
import app.market_ledger.models
import app.messaging.models
import app.metrics.models
import app.order_sources.models
import app.overlay_studio.models
import app.pricing.models
import app.procurement.models
import app.product_events.models
import app.promotions.models
import app.public_api.models
import app.referrals.models
import app.reviews.models
import app.risk_providers.models
import app.site.models
import app.sms_providers.models
import app.social.models
import app.voice.models  # noqa: F401
from app.admin.models import (
    PlatformAdmin,
    RepairActionRecord,
    SupportCase,
    SupportCaseMessage,
)
from app.auth.identities import AuthIdentity, AuthToken
from app.auth.models import AuthSession, Device, OtpChallenge, RefreshToken
from app.billing.balance_models import BalanceEntry, ShopBalance
from app.billing.models import (
    BillingAttempt,
    BillingProviderCustomer,
    BillingTransaction,
    BillingWebhookEvent,
    PlayPurchaseToken,
    SubscriptionEvent,
)
from app.billing.online_models import OnlinePayment
from app.common.audit import AuditLog
from app.common.feature_flags import FeatureFlag
from app.common.idempotency import IdempotencyKey
from app.common.outbox import OutboxEvent
from app.common.provider_health import ProviderHealth
from app.consignments.models import Consignment, ConsignmentItem
from app.couriers.models import (
    CourierAccount,
    CourierBookingAttempt,
    CourierEvent,
    CourierRawPayload,
    CourierReturnRequest,
    CourierSyncCursor,
    CourierWebhookDelivery,
    ProviderPayment,
)
from app.customers.crm_models import (
    CustomerActivity,
    CustomerFollowUp,
    CustomerTag,
    CustomerTagLink,
)
from app.customers.models import Customer, CustomerAddress
from app.db.base import Base
from app.entitlements.models import Subscription
from app.entitlements.usage import UsageCounter
from app.expenses.models import Expense, ExpenseAllocation
from app.exports.models import ExportJob
from app.imports.models import ImportBatch, ImportRow
from app.ledger.models import LedgerEntry
from app.money.models import CodReceivable
from app.notifications.delivery import NotificationDelivery, NotificationPreference
from app.notifications.models import Notification
from app.orders.models import Order, OrderItem
from app.payouts.models import (
    Payout,
    PayoutAdjustment,
    PayoutLine,
    PayoutSourceFile,
)
from app.privacy.models import DeletionRequest
from app.products.models import Product, StockMovement
from app.profit.models import ConsignmentCharge, ProfitSnapshot
from app.reconciliation.models import CaseEvent, ReconciliationCase, ReconciliationItem
from app.sync.models import SyncMutation
from app.tenants.models import Tenant, TenantUser
from app.users.models import User

__all__ = [
    "AuditLog",
    "AuthIdentity",
    "AuthSession",
    "AuthToken",
    "BalanceEntry",
    "Base",
    "BillingAttempt",
    "BillingProviderCustomer",
    "BillingTransaction",
    "BillingWebhookEvent",
    "CaseEvent",
    "CodReceivable",
    "Consignment",
    "ConsignmentCharge",
    "ConsignmentItem",
    "CourierAccount",
    "CourierBookingAttempt",
    "CourierEvent",
    "CourierRawPayload",
    "CourierReturnRequest",
    "CourierSyncCursor",
    "CourierWebhookDelivery",
    "Customer",
    "CustomerActivity",
    "CustomerAddress",
    "CustomerFollowUp",
    "CustomerTag",
    "CustomerTagLink",
    "DeletionRequest",
    "Device",
    "Expense",
    "ExpenseAllocation",
    "ExportJob",
    "FeatureFlag",
    "IdempotencyKey",
    "ImportBatch",
    "ImportRow",
    "LedgerEntry",
    "Notification",
    "NotificationDelivery",
    "NotificationPreference",
    "OnlinePayment",
    "Order",
    "OrderItem",
    "OtpChallenge",
    "OutboxEvent",
    "Payout",
    "PayoutAdjustment",
    "PayoutLine",
    "PayoutSourceFile",
    "PlatformAdmin",
    "PlayPurchaseToken",
    "Product",
    "ProfitSnapshot",
    "ProviderHealth",
    "ProviderPayment",
    "ReconciliationCase",
    "ReconciliationItem",
    "RefreshToken",
    "RepairActionRecord",
    "ShopBalance",
    "StockMovement",
    "Subscription",
    "SubscriptionEvent",
    "SupportCase",
    "SupportCaseMessage",
    "SyncMutation",
    "Tenant",
    "TenantUser",
    "UsageCounter",
    "User",
]
