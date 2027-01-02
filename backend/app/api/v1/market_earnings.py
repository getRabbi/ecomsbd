"""Attribution and commission routes (V5 §7, Phase M3).

* ``creator_router`` (CREATOR): the earnings summary, the dashboard (chart, links and one
  list of what happened: :mod:`app.commissions.dashboard`), the creator-safe list of
  attributed orders, claims.
* ``seller_router`` (SELLER, ``market_enabled``): tag a creator on an order
  (``market.tag``), decide claims, the attribution line on an order, the shop's
  active codes for the composer.
* ``shared_router`` (both): commissions and their history. A shop needs
  ``market.money``; a creator workspace ``market.view``.

A creator never sees a customer (§3.13): attributed orders carry the number,
date, district, item names and quantities, item revenue and parcel status.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from datetime import timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import DbSession, Principal, SettingsDep, get_tenant_principal
from app.api.v1.market import market_access
from app.api.v1.market_deals import _listing_cards, _seller_names
from app.attribution.codes import normalize_code
from app.attribution.models import (
    AttributionStatus,
    MarketAttributionClaim,
    MarketOrderAttribution,
)
from app.attribution.service import AttributionService, active_codes, customer_discount_paisa
from app.commissions import dashboard
from app.commissions.models import (
    RELEASED_STATES,
    CommissionState,
    MarketCommission,
    MarketCommissionAdjustment,
    MarketCommissionTransition,
)
from app.core.clock import utc_now
from app.core.errors import NotFoundError
from app.creators.models import CreatorProfile
from app.db.tenancy import allow_cross_tenant
from app.hires.models import Hire, HireMilestone, MilestoneKind, MilestoneState
from app.hires.tracking import hire_codes
from app.market.contracts import ContractService
from app.market.deal_models import MarketContract
from app.market.models import MarketListing
from app.market.terms import TermsV1
from app.market_ledger.statements import next_period_end
from app.tenants.models import TenantKind
from app.tenants.roles import Permission

seller_router = APIRouter(prefix="/market", tags=["market-earnings"])
creator_router = APIRouter(prefix="/market", tags=["market-earnings"])
shared_router = APIRouter(prefix="/market", tags=["market-earnings"])

Viewer = Annotated[Principal, Depends(market_access(Permission.MARKET_VIEW))]
Manager = Annotated[Principal, Depends(market_access(Permission.MARKET_MANAGE))]
Tagger = Annotated[Principal, Depends(market_access(Permission.MARKET_TAG))]


def _money_access() -> Callable[..., Coroutine[Any, Any, Principal]]:
    """A shop's money people (``market.money``); anyone in a creator workspace."""

    async def _dependency(
        principal: Annotated[Principal, Depends(get_tenant_principal)], db: DbSession
    ) -> Principal:
        creator = principal.tenant_kind == str(TenantKind.CREATOR)
        needed = Permission.MARKET_VIEW if creator else Permission.MARKET_MONEY
        return await market_access(needed)(principal, db)

    return _dependency


MoneyViewer = Annotated[Principal, Depends(_money_access())]


def _attributions(db: DbSession, settings: SettingsDep) -> AttributionService:
    return AttributionService(db, settings)


Attributions = Annotated[AttributionService, Depends(_attributions)]


# ----------------------------------------------------------------- views ---

#: What each state is called to a person (§5.1.2: money always says its state).
_BUCKET = {
    CommissionState.TRACKED: "tracked",
    CommissionState.PENDING: "pending",
    CommissionState.EARNED: "on_hold",
    CommissionState.RELEASABLE: "due",
    CommissionState.RELEASED: "available",
    CommissionState.STATEMENTED: "due",
    CommissionState.SETTLED: "paid",
    CommissionState.PAID_OUT: "paid",
    CommissionState.VOID: "void",
}


def _amount(row: MarketCommission) -> tuple[int, bool]:
    """``(net to the creator, is an estimate)``: TRACKED/PENDING show the expected quote."""
    if row.state in (CommissionState.TRACKED, CommissionState.PENDING):
        return int((row.expected_quote or {}).get("net_to_creator_paisa") or 0), True
    if row.state == CommissionState.VOID:
        return 0, False
    return row.net_to_creator_paisa, False


def _commission_view(row: MarketCommission, *, seller: bool) -> dict[str, Any]:
    amount, estimate = _amount(row)
    view: dict[str, Any] = {
        "id": row.id,
        "order_id": row.order_id,
        "contract_id": row.contract_id,
        "state": row.state,
        "bucket": _BUCKET[CommissionState(row.state)],
        "net_to_creator_paisa": amount,
        "estimate": estimate,
        "commission_paisa": row.commission_paisa,
        "bonus_paisa": row.bonus_paisa,
        "rate_bps": row.rate_bps,
        "base_paisa": row.base_paisa,
        "tds_paisa": row.tds_paisa,
        "hold_until": row.hold_until,
        "frozen": row.frozen,
        "integrity_hold": row.integrity_hold,
        "pending_reason": row.pending_reason,
        "void_reason": row.void_reason,
        "earned_at": row.earned_at,
        "releasable_at": row.releasable_at,
        # The platform fee is the seller's business: a creator's "why?" skips it.
        "explain": [
            s for s in (row.explain or []) if seller or s.get("step") not in ("fee", "fee_discount")
        ],
        "created_at": row.created_at,
    }
    if seller:
        view["fee_bps"] = row.fee_bps
        view["fee_paisa"] = row.fee_paisa
        view["fee_discount_paisa"] = row.fee_discount_paisa
        view["promotion_id"] = row.promotion_id
        view["seller_cost_paisa"] = (
            row.seller_cost_paisa
            if not estimate
            else int((row.expected_quote or {}).get("seller_cost_paisa") or 0)
        )
    return view


def _attribution_view(row: MarketOrderAttribution) -> dict[str, Any]:
    """Creator-safe (§3.13): no customer name, phone or address."""
    return {
        "id": row.id,
        "order_id": row.order_id,
        "contract_id": row.contract_id,
        "listing_id": row.listing_id,
        "method": row.method,
        "status": row.status,
        "order_number": row.order_number,
        "order_created_at": row.order_created_at,
        "district": row.district,
        "items": list(row.items_summary or []),
        "item_revenue_paisa": row.item_revenue_paisa,
        "last_consignment_status": row.last_consignment_status,
        "locked": row.locked_at is not None,
    }


# --------------------------------------------------------- creator routes ---


@creator_router.get("/earnings/summary", summary="Tracked, pending, on hold, due and paid")
async def earnings_summary(
    principal: Viewer, db: DbSession, settings: SettingsDep
) -> dict[str, Any]:
    rows = (
        await db.scalars(
            sa.select(MarketCommission).where(
                MarketCommission.creator_tenant_id == principal.require_tenant()
            )
        )
    ).all()
    buckets: dict[str, dict[str, int]] = {}
    for row in rows:
        name = _BUCKET[CommissionState(row.state)]
        amount, _estimate = _amount(row)
        entry = buckets.setdefault(name, {"count": 0, "amount_paisa": 0})
        entry["count"] += 1
        entry["amount_paisa"] += amount
    clawbacks = int(
        await db.scalar(
            sa.select(
                sa.func.coalesce(sa.func.sum(MarketCommissionAdjustment.amount_paisa), 0)
            ).where(
                MarketCommissionAdjustment.creator_tenant_id == principal.require_tenant(),
                MarketCommissionAdjustment.state == "OPEN",
                MarketCommissionAdjustment.direction == "DEBIT_CREATOR",
            )
        )
        or 0
    )
    now = utc_now()
    # Part of ``due``: the return time is over, and no weekly list has it yet. One that waits
    # for a shop's wallet comes into the balance instead, never onto a list.
    ready = [
        row
        for row in rows
        if row.state == CommissionState.RELEASABLE and row.settlement_mode != "ESCROW"
    ]
    straight = [row for row in rows if row.state == CommissionState.SETTLED]
    months: dict[str, int] = {}
    for offset in range(5, -1, -1):
        local = (now + timedelta(hours=6)).replace(day=1)
        year, month = local.year, local.month - offset
        while month <= 0:
            month += 12
            year -= 1
        months[f"{year:04d}-{month:02d}"] = 0
    for row in rows:
        if row.earned_at is None or row.state == CommissionState.VOID:
            continue
        key = (row.earned_at + timedelta(hours=6)).strftime("%Y-%m")
        if key in months:
            months[key] += row.net_to_creator_paisa
    held = sorted(
        (row for row in rows if row.state == CommissionState.EARNED and row.hold_until),
        key=lambda row: row.hold_until or now,
    )[:10]
    upcoming = [
        {
            "commission_id": row.id,
            "hold_until": row.hold_until,
            "amount_paisa": row.net_to_creator_paisa,
        }
        for row in held
    ]
    return {
        "buckets": buckets,
        "open_clawbacks_paisa": clawbacks,
        "months": [{"month": key, "earned_paisa": value} for key, value in months.items()],
        "next_releases": upcoming,
        "eligible": {
            "count": len(ready),
            "amount_paisa": sum(row.net_to_creator_paisa for row in ready),
        },
        # Part of ``paid``: what shops sent straight; the rest was withdrawn.
        "paid_by_shops": {
            "count": len(straight),
            "amount_paisa": sum(row.net_to_creator_paisa for row in straight),
        },
        "hires_paid": await _hires_paid(db, principal.require_tenant()),
        **await _money_side(db, settings, principal.require_tenant()),
    }


async def _hires_paid(db: DbSession, creator: uuid.UUID) -> dict[str, int]:
    """Paid for hires straight from shops, less what the creator gave back. Money that
    ecomsbd held is in ``balance`` instead."""
    amount = HireMilestone.amount_paisa
    back = HireMilestone.kind == MilestoneKind.RETURN
    count, total = (
        await db.execute(
            sa.select(
                sa.func.count(sa.distinct(HireMilestone.hire_id)).filter(sa.not_(back)),
                sa.func.coalesce(sa.func.sum(sa.case((back, -amount), else_=amount)), 0),
            ).where(
                HireMilestone.creator_tenant_id == creator,
                HireMilestone.state == MilestoneState.CONFIRMED,
            )
        )
    ).one()
    return {"count": int(count), "amount_paisa": int(total)}


async def _money_side(db: DbSession, settings: SettingsDep, creator: uuid.UUID) -> dict[str, Any]:
    """How the creator is paid and, once money of theirs went through a wallet, the balance."""
    from app.market_ledger.escrow import EscrowService

    escrow = EscrowService(db, settings)
    side = await escrow.creator_side(creator) | {"next_statement_at": next_period_end(utc_now())}
    if side["settlement_mode"] == "ESCROW":
        side["balance"] = await escrow.creator_view(creator)
    return side


Period = Annotated[dashboard.Range, Query(alias="range")]


def _named(card: dict[str, Any] | None) -> dict[str, Any]:
    """A listing's title and picture, as a line of the dashboard shows them."""
    images = (card or {}).get("image_urls") or []
    return {
        "title_en": (card or {}).get("title_en"),
        "title_bn": (card or {}).get("title_bn"),
        "image_url": images[0] if images else None,
    }


@creator_router.get("/earnings/series", summary="Earned per day, week or month")
async def earnings_series(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    period: Period = dashboard.Range.MONTH,
) -> dict[str, Any]:
    view = await dashboard.series(db, principal.require_tenant(), period)
    cards = await _listing_cards(db, settings, {row["listing_id"] for row in view["top_links"]})
    for row in view["top_links"]:
        row |= _named(cards.get(row["listing_id"]))
    return view


@creator_router.get("/earnings/links", summary="What each of your links brought")
async def earnings_links(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    period: Period = dashboard.Range.MONTH,
) -> dict[str, Any]:
    view = await dashboard.links(db, settings, principal.require_tenant(), period)
    items = view["items"]
    ids = [row["contract_id"] for row in items]
    contracts = ContractService(db, settings)
    links, codes = await contracts.links_of(ids), await contracts.promo_codes_of(ids)
    cards = await _listing_cards(db, settings, {row["listing_id"] for row in items})
    shops = await _seller_names(db, {row["seller_tenant_id"] for row in items})
    for row in items:
        live = next((x for x in links.get(row["contract_id"], []) if x.disabled_at is None), None)
        code = codes.get(row["contract_id"])
        row |= {
            **_named(cards.get(row["listing_id"])),
            "seller_name": shops.get(row.pop("seller_tenant_id"), ""),
            "path": f"/go/{live.code}" if live is not None else None,
            "code": code.code if code is not None and code.disabled_at is None else None,
        }
    return view


@creator_router.get("/earnings/activity", summary="Everything that moved your money, newest first")
async def earnings_activity(
    principal: Viewer,
    db: DbSession,
    settings: SettingsDep,
    cursor: str | None = Query(default=None, max_length=80),
) -> dict[str, Any]:
    view = await dashboard.activity(db, principal.require_tenant(), cursor)
    items = view["items"]
    cards = await _listing_cards(
        db, settings, {row["listing_id"] for row in items if row.get("listing_id")}
    )
    shops = await _seller_names(
        db, {row["seller_tenant_id"] for row in items if row.get("seller_tenant_id")}
    )
    for row in items:
        if row["kind"] in (dashboard.ActivityKind.COMMISSION, dashboard.ActivityKind.RETURNED):
            row["state"] = _BUCKET[CommissionState(row["state"])]
        title = row.pop("title", None)
        name = _named(cards.get(row.pop("listing_id", None)))
        if title:
            name |= {"title_en": title, "title_bn": title}
        row |= {**name, "seller_name": shops.get(row.pop("seller_tenant_id", None))}
    return view


@creator_router.get("/attributions", summary="Orders that count for you (no customer details)")
async def my_attributions(
    principal: Viewer,
    db: DbSession,
    offset: int = Query(default=0, ge=0, le=5000),
) -> dict[str, Any]:
    rows = (
        await db.scalars(
            sa.select(MarketOrderAttribution)
            .where(MarketOrderAttribution.creator_tenant_id == principal.require_tenant())
            .order_by(MarketOrderAttribution.created_at.desc())
            .offset(offset)
            .limit(51)
        )
    ).all()
    commissions: dict[uuid.UUID, list[MarketCommission]] = {}
    if rows:
        for found in (
            await db.scalars(
                sa.select(MarketCommission).where(
                    MarketCommission.attribution_id.in_([r.id for r in rows[:50]])
                )
            )
        ).all():
            commissions.setdefault(found.attribution_id, []).append(found)
    items = []
    for row in rows[:50]:
        view = _attribution_view(row)
        view["commissions"] = [
            _commission_view(c, seller=False) for c in commissions.get(row.id, [])
        ]
        items.append(view)
    return {"items": items, "next_offset": offset + 50 if len(rows) > 50 else None}


class ClaimPayload(BaseModel):
    contract_id: uuid.UUID
    order_number: str = Field(min_length=3, max_length=40)
    note: str | None = Field(default=None, max_length=500)


def _claim_view(row: MarketAttributionClaim) -> dict[str, Any]:
    return {
        "id": row.id,
        "contract_id": row.contract_id,
        "order_number": row.order_number,
        "note": row.note,
        "state": row.state,
        "decline_reason": row.decline_reason,
        "decided_at": row.decided_at,
        "created_at": row.created_at,
    }


@creator_router.post("/attribution-claims", status_code=201, summary="Claim an order as yours")
async def create_claim(
    payload: ClaimPayload, principal: Manager, attributions: Attributions
) -> dict[str, Any]:
    row = await attributions.claim(
        principal.require_tenant(),
        contract_id=payload.contract_id,
        order_number=payload.order_number,
        note=payload.note,
    )
    return _claim_view(row)


@shared_router.get("/attribution-claims", summary="Claims (received, or yours)")
async def list_claims(principal: Viewer, db: DbSession, state: str | None = None) -> dict[str, Any]:
    stmt = sa.select(MarketAttributionClaim)
    if state:
        stmt = stmt.where(MarketAttributionClaim.state == state)
    rows = (
        await db.scalars(stmt.order_by(MarketAttributionClaim.created_at.desc()).limit(200))
    ).all()
    handles: dict[uuid.UUID, str | None] = {}
    if principal.tenant_kind != str(TenantKind.CREATOR) and rows:
        with allow_cross_tenant("market claims: the claiming creator's handle"):
            handles = dict(
                (
                    await db.execute(
                        sa.select(CreatorProfile.tenant_id, CreatorProfile.handle).where(
                            CreatorProfile.tenant_id.in_({r.creator_tenant_id for r in rows})
                        )
                    )
                )
                .tuples()
                .all()
            )
    return {
        "items": [
            {**_claim_view(row), "creator_handle": handles.get(row.creator_tenant_id)}
            for row in rows
        ]
    }


# ---------------------------------------------------------- seller routes ---


class TagPayload(BaseModel):
    order_id: uuid.UUID
    contract_id: uuid.UUID


@seller_router.post("/attributions", status_code=201, summary="Tag a creator on an order")
async def tag_order(
    payload: TagPayload, principal: Tagger, attributions: Attributions
) -> dict[str, Any]:
    row = await attributions.tag(principal.require_tenant(), payload.order_id, payload.contract_id)
    return _attribution_view(row)


class ClaimDecision(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=200)


@seller_router.post("/attribution-claims/{claim_id}/decide", summary="Approve or decline a claim")
async def decide_claim(
    claim_id: uuid.UUID, payload: ClaimDecision, principal: Manager, attributions: Attributions
) -> dict[str, Any]:
    row = await attributions.decide_claim(
        principal.require_tenant(),
        claim_id,
        approve=payload.approve,
        user_id=principal.user_id,
        reason=payload.reason,
    )
    return _claim_view(row)


@seller_router.get("/orders/{order_id}/attribution", summary="The creator an order counts for")
async def order_attribution(
    order_id: uuid.UUID, principal: Viewer, db: DbSession
) -> dict[str, Any]:
    row = await db.scalar(
        sa.select(MarketOrderAttribution)
        .where(
            MarketOrderAttribution.order_id == order_id,
            MarketOrderAttribution.seller_tenant_id == principal.require_tenant(),
        )
        .order_by(MarketOrderAttribution.created_at.desc())
        .limit(1)
    )
    if row is None or row.status != AttributionStatus.ACTIVE:
        return {"attribution": None}
    with allow_cross_tenant("order detail: the creator's public name"):
        creator = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == row.creator_tenant_id)
        )
    commissions = (
        await db.scalars(
            sa.select(MarketCommission)
            .where(MarketCommission.attribution_id == row.id)
            .order_by(MarketCommission.created_at)
        )
    ).all()
    money = principal.can(Permission.MARKET_MONEY)
    return {
        "attribution": {
            **_attribution_view(row),
            "creator": {
                "name": creator.display_name if creator else "",
                "handle": creator.handle if creator else None,
            },
            "code": (row.evidence or {}).get("code"),
        },
        "commissions": [_commission_view(c, seller=True) for c in commissions] if money else [],
    }


@seller_router.get("/codes", summary="The shop's active creator codes (composer autocomplete)")
async def list_codes(
    principal: Tagger, db: DbSession, q: str | None = Query(default=None, max_length=20)
) -> dict[str, Any]:
    codes = await active_codes(db, principal.require_tenant())
    needle = normalize_code(q or "")
    picked = sorted(code for code in codes if code.startswith(needle))[:20]
    contracts = {
        row.id: row
        for row in (
            await db.scalars(
                sa.select(MarketContract).where(
                    MarketContract.id.in_([codes[code] for code in picked])
                )
            )
        ).all()
    }
    with allow_cross_tenant("composer: the creators behind the shop's codes"):
        profiles = {
            row.tenant_id: row
            for row in (
                await db.scalars(
                    sa.select(CreatorProfile).where(
                        CreatorProfile.tenant_id.in_(
                            {c.creator_tenant_id for c in contracts.values()}
                        )
                    )
                )
            ).all()
        }
    items = []
    for code in picked:
        contract = contracts.get(codes[code])
        profile = profiles.get(contract.creator_tenant_id) if contract else None
        terms = TermsV1.model_validate(contract.terms_snapshot) if contract else None
        items.append(
            {
                "code": code,
                "contract_id": codes[code],
                "creator_name": profile.display_name if profile else "",
                "creator_handle": profile.handle if profile else None,
                "customer_discount_bps": terms.customer_discount_bps if terms else 0,
            }
        )
    # V6: codes of paid hires without a commission contract (no shopper discount).
    hires = await hire_codes(db, principal.require_tenant())
    for code in sorted(c for c in hires if c.startswith(needle) and c not in codes):
        if len(items) >= 20:
            break
        items.append(await _hire_code(db, code, hires[code]))
    return {"items": items}


async def _hire_code(db: DbSession, code: str, hire_id: uuid.UUID) -> dict[str, Any]:
    with allow_cross_tenant("composer: the creator behind a hire's code"):
        profile = await db.scalar(
            sa.select(CreatorProfile)
            .join(Hire, Hire.creator_tenant_id == CreatorProfile.tenant_id)
            .where(Hire.id == hire_id)
        )
    return {
        "code": code,
        "contract_id": None,
        "hire_id": hire_id,
        "creator_name": profile.display_name if profile else "",
        "creator_handle": profile.handle if profile else None,
        "customer_discount_bps": 0,
    }


class CodeItem(BaseModel):
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    unit_price_paisa: int = Field(default=0, ge=0)
    quantity: int = Field(default=1, ge=1, le=10_000)


class CodeCheck(BaseModel):
    code: str = Field(min_length=2, max_length=20)
    items: list[CodeItem] = Field(default_factory=list, max_length=100)


@seller_router.post(
    "/codes/check", summary="Is this a live creator code, and its customer discount"
)
async def check_code(payload: CodeCheck, principal: Tagger, db: DbSession) -> dict[str, Any]:
    """The composer previews the shopper's discount and puts it in the order's
    discount, so the existing COD rule (items + delivery − discount) applies it."""
    codes = await active_codes(db, principal.require_tenant())
    code = normalize_code(payload.code)
    contract_id = codes.get(code)
    if contract_id is None:
        hires = await hire_codes(db, principal.require_tenant())
        if code in hires:
            found = await _hire_code(db, code, hires[code])
            return {"valid": True, **found, "discount_paisa": 0}
        return {"valid": False, "code": code}
    contract = await db.get(MarketContract, contract_id)
    if contract is None:
        return {"valid": False, "code": code}
    listing = await db.get(MarketListing, contract.listing_id)
    terms = TermsV1.model_validate(contract.terms_snapshot)
    with allow_cross_tenant("composer: the creator behind a code"):
        profile = await db.scalar(
            sa.select(CreatorProfile).where(CreatorProfile.tenant_id == contract.creator_tenant_id)
        )
    discount = (
        customer_discount_paisa(
            terms,
            payload.items,
            product_id=listing.product_id,
            variant_ids=list(listing.variant_ids or []),
        )
        if listing is not None
        else 0
    )
    return {
        "valid": True,
        "code": code,
        "contract_id": contract.id,
        "creator_name": profile.display_name if profile else "",
        "creator_handle": profile.handle if profile else None,
        "customer_discount_bps": terms.customer_discount_bps,
        "discount_paisa": discount,
    }


# ---------------------------------------------------------- shared routes ---


@shared_router.get("/commissions", summary="Commissions (yours, or on your orders)")
async def list_commissions(
    principal: MoneyViewer,
    db: DbSession,
    state: str | None = None,
    offset: int = Query(default=0, ge=0, le=5000),
) -> dict[str, Any]:
    stmt = sa.select(MarketCommission)
    if state:
        stmt = stmt.where(MarketCommission.state == state)
    rows = (
        await db.scalars(
            stmt.order_by(MarketCommission.created_at.desc()).offset(offset).limit(101)
        )
    ).all()
    seller = principal.tenant_kind != str(TenantKind.CREATOR)
    attributions = {
        row.id: row
        for row in (
            await db.scalars(
                sa.select(MarketOrderAttribution).where(
                    MarketOrderAttribution.id.in_({r.attribution_id for r in rows[:100]})
                )
            )
        ).all()
    }
    items = []
    for row in rows[:100]:
        attribution = attributions.get(row.attribution_id)
        view = _commission_view(row, seller=seller)
        view["order_number"] = attribution.order_number if attribution else None
        items.append(view)
    return {"items": items, "next_offset": offset + 100 if len(rows) > 100 else None}


@shared_router.get("/commissions/{commission_id}", summary="One commission with its history")
async def get_commission(
    commission_id: uuid.UUID, principal: MoneyViewer, db: DbSession
) -> dict[str, Any]:
    row = await db.get(MarketCommission, commission_id)
    if row is None:
        raise NotFoundError("Commission not found")
    seller = principal.tenant_kind != str(TenantKind.CREATOR)
    transitions = (
        await db.scalars(
            sa.select(MarketCommissionTransition)
            .where(MarketCommissionTransition.commission_id == row.id)
            .order_by(MarketCommissionTransition.occurred_at)
        )
    ).all()
    adjustments = (
        await db.scalars(
            sa.select(MarketCommissionAdjustment).where(
                MarketCommissionAdjustment.commission_id == row.id
            )
        )
    ).all()
    attribution = await db.get(MarketOrderAttribution, row.attribution_id)
    return {
        **_commission_view(row, seller=seller),
        "expected_quote": row.expected_quote or {},
        "attribution": _attribution_view(attribution) if attribution else None,
        "transitions": [
            {
                "from": t.from_state,
                "to": t.to_state,
                "reason": t.reason_code,
                "at": t.occurred_at,
            }
            for t in transitions
        ],
        "adjustments": [
            {
                "kind": a.kind,
                "direction": a.direction,
                "amount_paisa": a.amount_paisa,
                "state": a.state,
                "reason": a.reason_code,
            }
            for a in adjustments
        ],
        "released": row.state in RELEASED_STATES,
    }


__all__ = ["creator_router", "seller_router", "shared_router"]
