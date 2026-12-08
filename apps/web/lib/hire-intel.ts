/**
 * V6 Phase H5 on the web: predicted views (§4.1), price advice (§4.2), Value Score
 * (§4.3), matching (§4.4) and the suggested team (§4.5). Types mirror
 * `backend/app/discovery/hire/*`; the rules here are pure so the node tests can hold
 * them (and read the backend files they mirror). Predictions rank and advise; they
 * never change an amount (V6 invariant 8).
 */

export interface Quantiles {
  p10: number;
  p25: number;
  median: number;
  p75: number;
  p90: number;
}

/** `view_prediction()` in `backend/app/discovery/hire/service.py`. */
export interface PredictionView extends Quantiles {
  platform: string;
  format: string;
  /** What the platform will count for the content; the quantiles above are the placement's. */
  content: Quantiles;
  exposure: number;
  learned: boolean;
  videos: number;
  tier: string;
}

/** Where P10, P25, the median and P90 sit on a bar from P10 to P90 (per cent). */
export function predictionBar(p: Pick<Quantiles, 'p10' | 'p25' | 'median' | 'p90'>): {
  p25: number;
  median: number;
} {
  const span = p.p90 - p.p10;
  if (span <= 0) return { p25: 50, median: 50 };
  const at = (v: number) => Math.round(((v - p.p10) / span) * 100);
  return { p25: at(p.p25), median: at(p.median) };
}

/** The share of the video's viewers who see the placement, when it is not all of them. */
export function exposurePercent(p: Pick<PredictionView, 'exposure'>): number | null {
  return p.exposure < 1 ? Math.round(p.exposure * 100) : null;
}

/** A CPM band (paisa per 1,000 views) and where it came from (`Band.as_dict()`). */
export interface CpmBand {
  p25_paisa: number;
  median_paisa: number;
  p75_paisa: number;
  /** `SETTLED` (≥ 30 settled hires) or `SEED` (the operator's starting estimate). */
  source: 'SETTLED' | 'SEED';
  settled_hires: number;
}

export interface AcceptancePart {
  hired: number;
  decided: number;
  rate_bps: number;
}

/** `GET /v1/opportunities/{id}/advice` (creator). */
export interface BidAdvice {
  item_id: string;
  platform: string;
  format: string;
  prediction: PredictionView | null;
  cpm: CpmBand | null;
  fair: { low_paisa: number; mid_paisa: number; high_paisa: number } | null;
  acceptance: { inside: AcceptancePart | null; above: AcceptancePart | null } | null;
  seeds_status: string;
}

export interface Span {
  p10: number;
  median: number;
  p90: number;
}

/** `POST /v1/hire/campaigns/advice` (seller). */
export interface BudgetAdvice {
  budget_paisa: number;
  format: string;
  platforms: string[];
  /** `CREATORS` (simulated over creators with view models), `BENCHMARK`, or `null` (no views). */
  basis: 'CREATORS' | 'BENCHMARK' | null;
  creators: number | null;
  typical_price_paisa: number | null;
  views: Span | null;
  clicks: Span | null;
  orders: Span | null;
  delivered_orders: Span | null;
  cpm: Partial<CpmBand> | null;
  rates: { ctr_bps: number; conversion_bps: number; delivered_bps: number } | null;
}

/** `rate_bps` → whole per cent. */
export function percentOf(bps: number): number {
  return Math.round(bps / 100);
}

/** What the wizard sends for advice; `null` until the budget step can ask. */
export function budgetAdviceBody(
  state: { budget: string; format: string; platforms: string[]; category: string },
): { budget_paisa: number; format: string; platforms: string[]; category: string | null } | null {
  const taka = Number(state.budget.replace(/,/g, '').trim());
  if (!Number.isFinite(taka) || taka <= 0 || !state.format || state.platforms.length === 0) return null;
  return {
    budget_paisa: Math.round(taka * 100),
    format: state.format,
    platforms: state.platforms,
    category: state.category || null,
  };
}

export const hireIntelEn = {
  'hire.i.views': 'Predicted views',
  'hire.i.range': '{low}–{high} in 8 of 10 posts',
  'hire.i.basis': 'From {n} verified videos',
  'hire.i.exposure': '{pct}% of the video’s viewers see this placement',
  'hire.i.learned': 'Adjusted with settled hires',
  'hire.i.fair': 'Fair range for you: {low}–{high}',
  'hire.i.fairNone': 'Prove a channel with verified videos here to see a fair range for you.',
  'hire.i.cpm': 'About {mid} per 1,000 views ({low}–{high})',
  'hire.i.source.SEED': 'Starting estimate',
  'hire.i.source.SETTLED': 'From {n} settled hires',
  'hire.i.acceptInside': 'Bids inside this range were hired {pct}% of the time ({n} bids).',
  'hire.i.acceptAbove': 'Bids above it: {pct}% ({n} bids).',
  'hire.i.budgetTitle': 'What this budget buys',
  'hire.i.advise': 'See what it buys',
  'hire.i.creators': '{n} creators at about {price} each',
  'hire.i.noCreator': 'Not enough for one creator at the typical price ({price}).',
  'hire.i.span': '{low}–{high}, likely {mid}',
  'hire.i.budgetViews': 'Views',
  'hire.i.budgetClicks': 'Clicks on your link',
  'hire.i.budgetOrders': 'Orders',
  'hire.i.budgetDelivered': 'Delivered orders',
  'hire.i.basis.BENCHMARK': 'From price benchmarks: no creator has a view model here yet.',
  'hire.i.basis.CREATORS': 'Simulated over creators with verified views.',
  'hire.i.noViews': 'This format has no views to count (no API or no post of its own).',
  'hire.i.adviceOnly': 'Estimates only: they never change a price or a payment.',
};

export const hireIntelBn: Record<keyof typeof hireIntelEn, string> = {
  'hire.i.views': 'সম্ভাব্য ভিউ',
  'hire.i.range': '১০টার মধ্যে ৮টা পোস্টে {low}–{high}',
  'hire.i.basis': '{n}টা যাচাই করা ভিডিও থেকে',
  'hire.i.exposure': 'ভিডিওর দর্শকদের {pct}% এই জায়গাটা দেখেন',
  'hire.i.learned': 'শেষ হওয়া হায়ার দিয়ে ঠিক করা',
  'hire.i.fair': 'আপনার জন্য ন্যায্য দাম: {low}–{high}',
  'hire.i.fairNone': 'আপনার জন্য ন্যায্য দাম দেখতে এখানে যাচাই করা ভিডিওসহ চ্যানেল প্রমাণ করুন।',
  'hire.i.cpm': 'প্রতি ১,০০০ ভিউতে প্রায় {mid} ({low}–{high})',
  'hire.i.source.SEED': 'শুরুর অনুমান',
  'hire.i.source.SETTLED': '{n}টা শেষ হওয়া হায়ার থেকে',
  'hire.i.acceptInside': 'এই সীমার মধ্যের বিডে {pct}% বার হায়ার হয়েছে ({n}টা বিড)।',
  'hire.i.acceptAbove': 'এর বেশি দামের বিডে: {pct}% ({n}টা বিড)।',
  'hire.i.budgetTitle': 'এই বাজেটে কী পাবেন',
  'hire.i.advise': 'কী পাবেন দেখুন',
  'hire.i.creators': 'প্রায় {price} করে {n} জন ক্রিয়েটর',
  'hire.i.noCreator': 'সাধারণ দামে ({price}) একজন ক্রিয়েটরের জন্যও যথেষ্ট নয়।',
  'hire.i.span': '{low}–{high}, সম্ভবত {mid}',
  'hire.i.budgetViews': 'ভিউ',
  'hire.i.budgetClicks': 'আপনার লিংকে ক্লিক',
  'hire.i.budgetOrders': 'অর্ডার',
  'hire.i.budgetDelivered': 'ডেলিভারি হওয়া অর্ডার',
  'hire.i.basis.BENCHMARK': 'দামের বেঞ্চমার্ক থেকে: এখানে এখনো কোনো ক্রিয়েটরের ভিউ মডেল নেই।',
  'hire.i.basis.CREATORS': 'যাচাই করা ভিউসহ ক্রিয়েটরদের দিয়ে হিসাব করা।',
  'hire.i.noViews': 'এই ফরম্যাটে গোনার মতো ভিউ নেই (API নেই বা নিজের পোস্ট নেই)।',
  'hire.i.adviceOnly': 'শুধু অনুমান: এতে কোনো দাম বা পেমেন্ট বদলায় না।',
};
