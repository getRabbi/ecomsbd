"""``ai_usage``: one row per model call a shop's request caused.

No message text, phone, name or model answer is stored — only what the call
cost and how it ended. ``cost_micro_usd`` is an **estimate** from configured
per-token prices; ``NULL`` means the price was not configured, not "free".
"""

from __future__ import annotations

from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PrimaryKeyMixin, TenantOwned, TimestampMixin

__all__ = ["AiUsage", "AiUsageOutcome", "AiUsagePurpose"]


class AiUsagePurpose(StrEnum):
    ORDER_PARSE = "order_parse"
    #: V5 WP-M1.3 marketplace calls (``app.market.ai``).
    MARKET_LISTING_COPILOT = "market_listing_copilot"
    MARKET_CONTENT_KIT = "market_content_kit"
    MARKET_MODERATION = "market_moderation"
    #: WP-M6.3: three suggested replies in deal chat.
    MARKET_SMART_REPLY = "market_smart_reply"
    #: V6 WP-H2.4: a campaign brief draft and a bid pitch draft (``app.hires.ai``).
    HIRE_BRIEF = "hire_brief"
    HIRE_PITCH = "hire_pitch"
    #: V6 WP-H3.5: a creator's video script and a seller's revision notes.
    HIRE_SCRIPT = "hire_script"
    HIRE_REVIEW = "hire_review"


class AiUsageOutcome(StrEnum):
    #: Answer received and it passed the schema.
    OK = "ok"
    #: Answer received but broke the schema; discarded.
    INVALID = "invalid"
    #: No usable answer (timeout, HTTP error, refusal ...); see ``error_code``.
    ERROR = "error"


class AiUsage(Base, TenantOwned, PrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ai_usage"
    __table_args__ = (
        sa.Index("ix_ai_usage_tenant_purpose_created", "tenant_id", "purpose", "created_at"),
    )

    purpose: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    provider: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    model: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    input_tokens: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    cost_micro_usd: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    latency_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    outcome: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: Machine code only (``timeout``, ``http_529`` ...), never provider text.
    error_code: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
