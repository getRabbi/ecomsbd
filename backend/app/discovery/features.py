"""The feature store (V5 spec §4.12): pre-joined records the rankers read.

A listing's record (``mkt:f:l:{id}`` in Redis, a JSON object, TTL 26 h) holds
everything Stage A and Stage B need about it: category, deal mode, commission
per delivered order, the seller's margin (internal only), 30-day counters,
category priors, κ, seller trust, capacity, eligibility, the sketch, the
moderation/overdue demotion. A feed reads up to 400 records with one MGET; a
missing record is built from the database in one batch and written back.

Records are rebuilt nightly (``discovery_stats_nightly``), dropped when the
listing changes (``market.listing.changed``), and their counters are bumped by
every rollup so the new-listing exposure guarantee (§4.8) sees fresh numbers.

A creator's :class:`ViewerContext` adds what the filters need: contracted and
hidden listings, followed sellers, sellers that share an owner (self-deal).
"""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.cache import get_cache
from app.core.clock import utc_now
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.tenancy import allow_cross_tenant
from app.discovery.models import DiscoveryEmbedding, DiscoveryEntityStats, EmbeddingEntity
from app.discovery.scoring import FALLBACK_OPEN_PRIOR, FALLBACK_TAKE_PRIOR, Item, Viewer
from app.discovery.vectors import fallback_sketch, mean, pack_f16, unpack_f16

__all__ = [
    "LISTING_TTL",
    "ViewerContext",
    "build_listing_records",
    "drop_listing_records",
    "item_from_record",
    "listing_records",
    "viewer_context",
]

log = get_logger(__name__)

LISTING_TTL = 26 * 3600
FATIGUE_TTL = 14 * 86_400
FATIGUE_MAX = 500
#: Analytics M6: a hidden deal stays out of the feeds this long (Undo ends it sooner).
HIDE_DAYS = 90
_KEY = "mkt:f:l:{}"


def _sketch_text(raw: bytes | None) -> str | None:
    return base64.b64encode(raw).decode() if raw else None


def _sketch_from(text: str | None) -> Any:
    if not text:
        return None
    try:
        return unpack_f16(base64.b64decode(text))
    except ValueError:
        return None


def _epoch(at: datetime | None) -> float | None:
    return at.timestamp() if at else None


def item_from_record(record: dict[str, Any], *, now: datetime | None = None) -> Item:
    now = now or utc_now()
    published = record.get("pub")
    hours = (now.timestamp() - published) / 3600 if published else 10_000.0
    demotion = float(record.get("dem", 1.0))
    sketch = _sketch_from(record.get("sk"))
    if sketch is None:
        sketch = fallback_sketch(record.get("cat") or "")
    return Item(
        id=record["id"],
        seller_id=record["seller"],
        category=record.get("cat") or "",
        deal_mode=record.get("mode") or "OPEN",
        per_delivered_paisa=int(record.get("cpo") or 0),
        margin_paisa=int(record.get("md") or 0),
        price_paisa=int(record.get("price") or 0),
        rate_bps=int(record.get("rate") or 0),
        has_discount=bool(record.get("disc")),
        age_days=max(0.0, hours / 24),
        impressions=int(record.get("imp") or 0),
        opens=int(record.get("op") or 0),
        takes=int(record.get("tk") or 0),
        open_prior=tuple(record.get("opr") or FALLBACK_OPEN_PRIOR),
        take_prior=tuple(record.get("tpr") or FALLBACK_TAKE_PRIOR),
        kappa=float(record.get("kap") or 1.0),
        seller_lb=record.get("slb"),
        seller_approved=int(record.get("sap") or 0),
        seller_declined=int(record.get("sdc") or 0),
        active_contracts=int(record.get("act") or 0),
        capacity=record.get("cap"),
        min_level=int(record.get("minl") or 1),
        districts=tuple(record.get("dis") or ()),
        auto_approve=dict(record.get("aa") or {}),
        sketch=sketch,
        demotion=demotion,
        live_impressions=int(record.get("lim") or 0),
        live_hours=hours,
        trending_z=float(record.get("tz") or 0.0),
    )


async def _stats(
    db: AsyncSession, entity_type: str, ids: Iterable[str]
) -> dict[str, DiscoveryEntityStats]:
    keys = sorted(set(ids))
    if not keys:
        return {}
    rows = (
        await db.scalars(
            sa.select(DiscoveryEntityStats).where(
                DiscoveryEntityStats.entity_type == entity_type,
                DiscoveryEntityStats.entity_id.in_(keys),
            )
        )
    ).all()
    return {row.entity_id: row for row in rows}


async def _stats_of(
    db: AsyncSession, wanted: dict[str, set[str]]
) -> dict[str, dict[str, DiscoveryEntityStats]]:
    """:func:`_stats` for several entity types in one round trip."""
    out: dict[str, dict[str, DiscoveryEntityStats]] = {kind: {} for kind in wanted}
    rows = await db.scalars(
        sa.select(DiscoveryEntityStats).where(
            sa.or_(
                *(
                    sa.and_(
                        DiscoveryEntityStats.entity_type == kind,
                        DiscoveryEntityStats.entity_id.in_(sorted(ids)),
                    )
                    for kind, ids in wanted.items()
                )
            )
        )
    )
    for row in rows.all():
        out[row.entity_type][row.entity_id] = row
    return out


async def build_listing_records(
    db: AsyncSession, settings: Settings, listing_ids: Sequence[uuid.UUID]
) -> dict[str, dict[str, Any]]:
    """Records for live listings, from the database (one batch of queries)."""
    from app.delivery_rules.models import ShopDeliveryRules
    from app.entitlements.service import EntitlementService
    from app.market.advisor import (
        COD_FEE_BPS,
        DEFAULT_DELIVERY_CHARGE_PAISA,
        AdviceInputs,
        fee_bps_for_plan,
        margin_per_delivered,
    )
    from app.market.contracts import seller_overdue
    from app.market.deal_models import ContractStatus, MarketContract
    from app.market.models import (
        ListingStatus,
        MarketListing,
        MarketListingTerms,
        MarketPublicListing,
    )
    from app.market.terms import TermsV1
    from app.products.models import Product

    ids = list(dict.fromkeys(listing_ids))
    if not ids:
        return {}
    with allow_cross_tenant("discovery: listing features for ranking"):
        listings = {
            row.id: row
            for row in (
                await db.scalars(
                    sa.select(MarketListing).where(
                        MarketListing.id.in_(ids), MarketListing.status == ListingStatus.ACTIVE
                    )
                )
            ).all()
        }
        if not listings:
            return {}
        public = {
            row.id: row
            for row in (
                await db.scalars(
                    sa.select(MarketPublicListing).where(MarketPublicListing.id.in_(listings))
                )
            ).all()
        }
        terms_rows = (
            await db.execute(
                sa.select(MarketListingTerms.listing_id, MarketListingTerms.terms)
                .join(
                    MarketListing,
                    sa.and_(
                        MarketListing.id == MarketListingTerms.listing_id,
                        MarketListing.current_terms_version == MarketListingTerms.version,
                    ),
                )
                .where(MarketListingTerms.listing_id.in_(listings))
            )
        ).all()
        products = {
            row.id: row
            for row in (
                await db.scalars(
                    sa.select(Product).where(
                        Product.id.in_({row.product_id for row in listings.values()})
                    )
                )
            ).all()
        }
        active: dict[uuid.UUID, int] = dict(
            (
                await db.execute(
                    sa.select(MarketContract.listing_id, sa.func.count())
                    .where(
                        MarketContract.listing_id.in_(listings),
                        MarketContract.status == ContractStatus.ACTIVE,
                    )
                    .group_by(MarketContract.listing_id)
                )
            )
            .tuples()
            .all()
        )
        sellers = {row.tenant_id for row in listings.values()}
        rules = {
            row.tenant_id: row
            for row in (
                await db.scalars(
                    sa.select(ShopDeliveryRules).where(ShopDeliveryRules.tenant_id.in_(sellers))
                )
            ).all()
        }
        fee_share: dict[uuid.UUID, float] = {}
        overdue: dict[uuid.UUID, bool] = {}
        for seller in sellers:
            plan = (await EntitlementService(db, settings=settings).plan_for(seller)).code
            fee_share[seller] = fee_bps_for_plan(settings, plan) / 10_000
            overdue[seller] = await seller_overdue(db, seller)
    terms: dict[uuid.UUID, TermsV1] = {}
    for listing_id, raw in terms_rows:
        try:
            terms[listing_id] = TermsV1.model_validate(raw)
        except ValueError:
            continue
    stats = await _stats_of(
        db,
        {
            "LISTING": {str(i) for i in listings},
            "SELLER": {str(s) for s in sellers},
            "CATEGORY": {row.category for row in listings.values()},
        },
    )
    listing_stats, seller_stats = stats["LISTING"], stats["SELLER"]
    category_stats = stats["CATEGORY"]
    sketches = dict(
        (
            await db.execute(
                sa.select(DiscoveryEmbedding.entity_id, DiscoveryEmbedding.sketch).where(
                    DiscoveryEmbedding.entity_type == str(EmbeddingEntity.LISTING),
                    DiscoveryEmbedding.entity_id.in_([str(i) for i in listings]),
                )
            )
        )
        .tuples()
        .all()
    )
    now = utc_now()
    records: dict[str, dict[str, Any]] = {}
    for listing_id, listing in listings.items():
        term = terms.get(listing_id)
        projection = public.get(listing_id)
        if term is None or projection is None:
            continue  # not live yet (no terms or no public projection)
        product = products.get(listing.product_id)
        price = listing.display_price_paisa
        cpo = projection.per_delivered_paisa
        rule = rules.get(listing.tenant_id)
        charges = [
            c
            for c in (
                (rule.inside_dhaka_charge_paisa if rule else 0),
                (rule.outside_dhaka_charge_paisa if rule else 0),
            )
            if c > 0
        ]
        delivery = round(sum(charges) / len(charges)) if charges else DEFAULT_DELIVERY_CHARGE_PAISA
        inputs = AdviceInputs(
            price_paisa=price,
            cost_paisa=max(0, product.cost_paisa if product else 0),
            delivery_charge_paisa=delivery,
            cod_fee_paisa=price * COD_FEE_BPS // 10_000,
            return_loss_paisa=delivery,
            delivery_rate=0.7,
            fee_share=fee_share.get(listing.tenant_id, 0.2),
        )
        margin = margin_per_delivered(inputs, term.rate_bps or 0)
        if term.basis == "FIXED":
            margin = (
                price
                - inputs.cost_paisa
                - int(cpo * (1 + inputs.fee_share))
                - delivery
                - inputs.cod_fee_paisa
            )
        in_stock = (
            product is None or not product.stock_tracking_enabled or product.stock_on_hand > 0
        )
        valid = not (
            (term.valid_from and now < term.valid_from)
            or (term.valid_until and now >= term.valid_until)
        )
        lstat = listing_stats.get(str(listing_id))
        sstat = seller_stats.get(str(listing.tenant_id))
        cstat = category_stats.get(listing.category)
        lp = lstat.params if lstat else {}
        sp = sstat.params if sstat else {}
        cp = cstat.params if cstat else {}
        demotion = 1.0
        if overdue.get(listing.tenant_id) or not in_stock or not valid:
            demotion = 0.0
        records[str(listing_id)] = {
            "id": str(listing_id),
            "seller": str(listing.tenant_id),
            "cat": listing.category,
            "mode": listing.deal_mode,
            "cpo": cpo,
            "md": margin,
            "price": price,
            "rate": term.rate_bps or 0,
            "disc": term.customer_discount_bps > 0,
            "pub": _epoch(listing.published_at),
            "imp": int(lp.get("impressions_30d", 0)),
            "op": int(lp.get("opens_30d", 0)),
            "tk": int(lp.get("takes_30d", 0)),
            "lim": int(lp.get("live_impressions", 0)),
            "opr": cp.get("open_prior"),
            "tpr": cp.get("take_prior"),
            "kap": float(lp.get("kappa", 1.0)),
            "slb": sp.get("delivered_lb"),
            "sap": int(sp.get("approved", 0)),
            "sdc": int(sp.get("declined", 0)),
            "act": int(active.get(listing_id, 0)),
            "cap": listing.max_creators,
            "minl": term.eligibility.min_level,
            "dis": list(term.eligibility.districts or []),
            "aa": listing.auto_approve or {},
            "sk": _sketch_text(sketches.get(str(listing_id))),
            "dem": demotion,
            "tz": float(lp.get("trending_z", 0.0)),
        }
    return records


async def listing_records(
    db: AsyncSession, settings: Settings, listing_ids: Sequence[uuid.UUID]
) -> dict[str, dict[str, Any]]:
    """Cached records (one MGET), building the missing ones in one batch."""
    keys = [str(i) for i in dict.fromkeys(listing_ids)]
    if not keys:
        return {}
    cache = get_cache()
    out: dict[str, dict[str, Any]] = {}
    try:
        values = await cache.get_many([_KEY.format(k) for k in keys])
    except Exception:
        values = [None] * len(keys)
    missing: list[uuid.UUID] = []
    for key, value in zip(keys, values, strict=True):
        if value:
            try:
                out[key] = json.loads(value)
                continue
            except ValueError:
                pass
        missing.append(uuid.UUID(key))
    if missing:
        built = await build_listing_records(db, settings, missing)
        for key, record in built.items():
            out[key] = record
            try:
                await cache.set(_KEY.format(key), json.dumps(record), ttl_seconds=LISTING_TTL)
            except Exception:
                break
    return out


async def drop_listing_records(listing_ids: Iterable[uuid.UUID | str]) -> None:
    cache = get_cache()
    for listing_id in listing_ids:
        try:
            await cache.delete(_KEY.format(listing_id))
        except Exception:
            return


async def bump_listing_counters(deltas: dict[str, dict[str, int]]) -> None:
    """Add a rollup's impressions/opens/takes to cached records (fresh exploration)."""
    if not deltas:
        return
    cache = get_cache()
    keys = list(deltas)
    try:
        values = await cache.get_many([_KEY.format(k) for k in keys])
    except Exception:
        return
    for key, value in zip(keys, values, strict=True):
        if not value:
            continue
        try:
            record = json.loads(value)
        except ValueError:
            continue
        delta = deltas[key]
        record["imp"] = int(record.get("imp") or 0) + delta.get("impressions", 0)
        record["op"] = int(record.get("op") or 0) + delta.get("opens", 0)
        record["tk"] = int(record.get("tk") or 0) + delta.get("takes", 0)
        published = record.get("pub")
        if published and utc_now().timestamp() - published <= 72 * 3600:
            record["lim"] = int(record.get("lim") or 0) + delta.get("impressions", 0)
        try:
            ttl = await cache.ttl(_KEY.format(key))
            await cache.set(
                _KEY.format(key), json.dumps(record), ttl_seconds=ttl if ttl > 0 else LISTING_TTL
            )
        except Exception:
            return


# ------------------------------------------------------------------ viewer ---


@dataclass(slots=True)
class ViewerContext:
    viewer: Viewer
    tenant_id: uuid.UUID
    contracted: set[str] = field(default_factory=set)
    hidden: set[str] = field(default_factory=set)
    saved: set[str] = field(default_factory=set)
    following: set[str] = field(default_factory=set)
    self_sellers: set[str] = field(default_factory=set)
    recent_takes: list[str] = field(default_factory=list)
    taken_sellers: set[str] = field(default_factory=set)


async def _interest(
    db: AsyncSession, tenant_id: uuid.UUID, niches: Sequence[str]
) -> tuple[Any, bool]:
    """The creator's interest sketch; cold start = mean of niche + profile sketches."""
    rows = (
        await db.execute(
            sa.select(
                DiscoveryEmbedding.entity_type,
                DiscoveryEmbedding.entity_id,
                DiscoveryEmbedding.sketch,
            ).where(
                sa.or_(
                    sa.and_(
                        DiscoveryEmbedding.entity_type.in_(
                            [
                                str(EmbeddingEntity.CREATOR_INTEREST),
                                str(EmbeddingEntity.CREATOR_PROFILE),
                            ]
                        ),
                        DiscoveryEmbedding.entity_id == str(tenant_id),
                    ),
                    sa.and_(
                        DiscoveryEmbedding.entity_type == str(EmbeddingEntity.CATEGORY),
                        DiscoveryEmbedding.entity_id.in_(list(niches) or [""]),
                    ),
                )
            )
        )
    ).all()
    by_type: dict[str, list[Any]] = {}
    for entity_type, entity_id, raw in rows:
        by_type.setdefault(entity_type, []).append((entity_id, unpack_f16(raw)))
    interest = by_type.get(str(EmbeddingEntity.CREATOR_INTEREST))
    if interest:
        return interest[0][1], True
    have = {entity_id for entity_id, _ in by_type.get(str(EmbeddingEntity.CATEGORY), [])}
    vectors = [vector for _, vector in by_type.get(str(EmbeddingEntity.CATEGORY), [])]
    vectors += [fallback_sketch(niche) for niche in niches if niche not in have]
    vectors += [vector for _, vector in by_type.get(str(EmbeddingEntity.CREATOR_PROFILE), [])]
    return mean(vectors), False


async def viewer_context(db: AsyncSession, tenant_id: uuid.UUID) -> ViewerContext:
    """The creator (``tenant_id``) as the ranker and the filters see them.

    Three round trips (each ~180 ms): the profile with its stats, then everything the
    filters need as one UNION ALL, then the interest sketch.
    """
    from app.creators.models import CreatorProfile, MarketFollow
    from app.db.types import GUID, TZDateTime
    from app.discovery.models import DiscoveryInteraction, InteractionKind
    from app.market.deal_models import ContractStatus, MarketContract
    from app.tenants.models import Tenant, TenantRole, TenantUser

    def part(tag: str, first: Any, second: Any = None, text: Any = None, at: Any = None) -> Any:
        return sa.select(
            sa.literal(tag).label("tag"),
            first.label("first"),
            (sa.cast(sa.null(), GUID) if second is None else second).label("second"),
            (sa.cast(sa.null(), sa.String) if text is None else text).label("text"),
            (sa.cast(sa.null(), TZDateTime) if at is None else at).label("at"),
        )

    with allow_cross_tenant("discovery: one creator's profile, contracts and interactions"):
        found = (
            await db.execute(
                sa.select(CreatorProfile, DiscoveryEntityStats.params)
                .select_from(Tenant)
                .outerjoin(CreatorProfile, CreatorProfile.tenant_id == Tenant.id)
                .outerjoin(
                    DiscoveryEntityStats,
                    sa.and_(
                        DiscoveryEntityStats.entity_type == "CREATOR",
                        DiscoveryEntityStats.entity_id == str(tenant_id),
                    ),
                )
                .where(Tenant.id == tenant_id)
            )
        ).first()
        profile, stats_params = (found[0], found[1]) if found else (None, None)
        hidden_since = utc_now().replace(microsecond=0)
        owners = sa.select(TenantUser.user_id).where(
            TenantUser.tenant_id == tenant_id, TenantUser.role == str(TenantRole.OWNER)
        )
        rows = (
            await db.execute(
                sa.union_all(
                    part(
                        "contract",
                        MarketContract.listing_id,
                        MarketContract.seller_tenant_id,
                        MarketContract.status,
                        MarketContract.started_at,
                    ).where(MarketContract.creator_tenant_id == tenant_id),
                    part(
                        "interaction",
                        DiscoveryInteraction.listing_id,
                        None,
                        DiscoveryInteraction.kind,
                        DiscoveryInteraction.occurred_at,
                    ).where(
                        DiscoveryInteraction.tenant_id == tenant_id,
                        DiscoveryInteraction.kind.in_(
                            [
                                str(InteractionKind.HIDE),
                                str(InteractionKind.UNHIDE),
                                str(InteractionKind.SAVE),
                                str(InteractionKind.UNSAVE),
                            ]
                        ),
                        DiscoveryInteraction.occurred_at >= hidden_since - timedelta(days=180),
                    ),
                    part("following", MarketFollow.followee_tenant_id).where(
                        MarketFollow.tenant_id == tenant_id
                    ),
                    part("self", TenantUser.tenant_id).where(
                        TenantUser.role == str(TenantRole.OWNER),
                        TenantUser.user_id.in_(owners),
                        TenantUser.tenant_id != tenant_id,
                    ),
                )
            )
        ).all()
    contracts = [(r.first, r.second, r.text, r.at) for r in rows if r.tag == "contract"]
    interactions = sorted(
        ((r.text, r.first, r.at) for r in rows if r.tag == "interaction"), key=lambda i: i[2]
    )
    following = {str(r.first) for r in rows if r.tag == "following"}
    self_sellers = {str(r.first) for r in rows if r.tag == "self"}
    niches = tuple(profile.niches or []) if profile else ()
    interest, _learned = await _interest(db, tenant_id, niches)
    contracted = {
        str(listing_id)
        for listing_id, _seller, status, _started in contracts
        if status in (ContractStatus.ACTIVE, ContractStatus.PAUSED)
    }
    params = stats_params or {}
    saved: set[str] = set()
    hidden: set[str] = set()
    for kind, listing_id, _at in interactions:
        if listing_id is None:
            continue
        key = str(listing_id)
        if kind == InteractionKind.HIDE:
            # Analytics M6: "Not interested" holds for 90 days (Undo ends it sooner).
            if _at >= hidden_since - timedelta(days=HIDE_DAYS):
                hidden.add(key)
        elif kind == InteractionKind.UNHIDE:
            hidden.discard(key)
        elif kind == InteractionKind.SAVE:
            saved.add(key)
        elif kind == InteractionKind.UNSAVE:
            saved.discard(key)
    views: dict[str, int] = {}
    try:
        raw = await get_cache().get(f"disc:fat:{tenant_id}")
        if raw:
            views = {k: int(v) for k, v in json.loads(raw).items()}
    except Exception:
        views = {}
    ordered = sorted(
        ((started, str(listing_id), str(seller)) for listing_id, seller, _s, started in contracts),
        reverse=True,
    )
    viewer = Viewer(
        id=str(tenant_id),
        level=profile.level if profile else 1,
        niches=niches,
        districts=tuple(profile.audience_districts or []) if profile else (),
        interest=interest,
        delivered=float(params.get("delivered", 0)),
        exposure_30d=float(params.get("exposure_30d", 0.0)),
        views=views,
    )
    return ViewerContext(
        viewer=viewer,
        tenant_id=tenant_id,
        contracted=contracted,
        hidden=hidden,
        saved=saved,
        following=following,
        self_sellers=self_sellers,
        recent_takes=[listing for _, listing, _ in ordered[:10]],
        taken_sellers={seller for _, _, seller in ordered},
    )


async def bump_fatigue(updates: dict[str, dict[str, int | None]]) -> None:
    """``{viewer: {listing: +n | None (reset on action)}}`` into ``disc:fat:{viewer}``."""
    cache = get_cache()
    for viewer, changes in updates.items():
        key = f"disc:fat:{viewer}"
        try:
            raw = await cache.get(key)
            current: dict[str, int] = json.loads(raw) if raw else {}
        except Exception:
            return
        for listing, delta in changes.items():
            if delta is None:
                current.pop(listing, None)
            else:
                current[listing] = current.get(listing, 0) + delta
        if len(current) > FATIGUE_MAX:
            current = dict(sorted(current.items(), key=lambda kv: kv[1])[-FATIGUE_MAX:])
        try:
            await cache.set(
                key, json.dumps(current, separators=(",", ":")), ttl_seconds=FATIGUE_TTL
            )
        except Exception:
            return


def encode_sketch(vector: Any) -> bytes:
    return pack_f16(vector)
