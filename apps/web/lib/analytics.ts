/**
 * Seller Analytics (ANALYTICS_PROMPT A1–A16): the report's types and the helpers behind the page
 * (its words are `s.an.*`). The API (`/market/seller/analytics`) counts with one set of
 * definitions (A2); this file only arranges what it returns. Real numbers only:
 * a value the API leaves out (null) is not shown, never replaced by a placeholder.
 */

export const PERIODS = [7, 30, 90] as const;
export type Period = (typeof PERIODS)[number];
export const DEFAULT_PERIOD: Period = 30;

export interface Change {
  pct: number | null;
  points: number | null;
  new: boolean;
  good: boolean | null;
}

export interface Totals {
  orders: number;
  delivered: number;
  returned: number;
  cancelled: number;
  on_way: number;
  finished: number;
  delivery_rate_bps: number | null;
  sales_paisa: number;
  commission_paisa: number;
  commission_paid_paisa: number;
  commission_due_paisa: number;
  back_per_taka_x100: number | null;
  cost_per_delivered_paisa: number | null;
}

export interface SeriesPoint {
  start: string;
  end: string;
  orders: number;
  delivered: number;
  returned: number;
  on_way: number;
  cancelled: number;
  delivery_rate_bps: number | null;
  sales_paisa: number;
  commission_paisa: number;
}

export type Quality = 'TOO_EARLY' | 'CHECK_RETURNS' | 'STAR' | 'PROMISING' | 'STEADY';

export interface CreatorRow extends Totals {
  creator_tenant_id: string;
  name: string;
  handle: string | null;
  avatar_url: string | null;
  platform: string;
  code: string | null;
  posts: number;
  clicks: number;
  people: number;
  click_to_order_bps: number | null;
  chip: Quality;
  previous_orders: number;
}

export interface SplitRow {
  key: string;
  orders: number;
  delivered: number;
  finished: number;
  sales_paisa: number;
  delivery_rate_bps: number | null;
}

export interface Insight {
  code: string;
  params: Record<string, string | number>;
  action: { kind: string; days?: number; creator_tenant_id?: string };
}

export interface ListingRow extends Totals {
  listing_id: string;
  title: string;
  title_bn: string | null;
  creators: number;
}

export interface Feedback {
  rating?: { rating: number | string; rating_avg?: string | null; reviews: number };
  reply_median_minutes?: number;
  statements?: { on_time: number; total: number };
  disputes?: { total: number; solved: number };
  recent?: { stars: number; text: string; submitted_at: string }[];
}

export interface AnalyticsReport {
  days: Period;
  listing: string | null;
  first_day: string;
  last_day: string;
  empty: boolean;
  cached?: boolean;
  current: Totals;
  previous: Totals;
  changes: Record<KpiKey, Change>;
  other_orders_rate_bps: number | null;
  series: SeriesPoint[];
  funnel: {
    people: number;
    clicks: number;
    bots: number;
    previews: number;
    orders: number;
    orders_of_people_bps: number | null;
    delivered: number;
    finished: number;
    delivery_rate_bps: number | null;
    returned: number;
    clicks_since: string | null;
  };
  creators: CreatorRow[];
  median_orders: number | null;
  splits: {
    platform: SplitRow[];
    method: SplitRow[];
    district: SplitRow[];
    district_note: { district: string; rate_pct: number } | null;
  };
  heatmap: { cells: number[][]; best: { weekday: number; slot: number } | null };
  listings: ListingRow[];
  feedback: Feedback;
  insights: Insight[];
}

export interface CreatorPanel {
  creator_tenant_id: string;
  days: number;
  totals: Totals;
  daily: { day: string; orders: number; posted: boolean }[];
  story: { code: string; params: { platform: string; date: string; orders: number; days: number } } | null;
  districts: SplitRow[];
  methods: SplitRow[];
  your_rating: { stars: number; count: number } | null;
}

export const KPI_KEYS = [
  'sales_paisa',
  'delivered',
  'delivery_rate_bps',
  'commission_paisa',
  'back_per_taka_x100',
  'cost_per_delivered_paisa',
] as const;
export type KpiKey = (typeof KPI_KEYS)[number];

/** Saturday first (A11), Asia/Dhaka. */
export const WEEKDAYS = ['sat', 'sun', 'mon', 'tue', 'wed', 'thu', 'fri'] as const;
/** The 5 time slots, in the API's order. */
export const SLOTS = ['morning', 'midday', 'afternoon', 'evening', 'night'] as const;

// ----------------------------------------------------------------- the URL ---

/** A3: period and listing live in the URL, so Back and shared links work. */
export function readPeriod(value: string | null | undefined): Period {
  const n = Number(value);
  return (PERIODS as readonly number[]).includes(n) ? (n as Period) : DEFAULT_PERIOD;
}

export function reportPath(days: Period, listing?: string | null): string {
  const q = new URLSearchParams({ days: String(days) });
  if (listing) q.set('listing_id', listing);
  return `/market/seller/analytics?${q.toString()}`;
}

export function csvPath(days: Period, listing?: string | null): string {
  return reportPath(days, listing).replace('/market/seller/analytics?', '/market/seller/analytics/export.csv?');
}

// ------------------------------------------------------------------ figures ---

export type SortKey =
  | 'name'
  | 'posts'
  | 'clicks'
  | 'orders'
  | 'click_to_order_bps'
  | 'delivery_rate_bps'
  | 'returned'
  | 'sales_paisa'
  | 'commission_paisa'
  | 'back_per_taka_x100';

export const SORT_KEYS: readonly SortKey[] = [
  'posts',
  'clicks',
  'orders',
  'click_to_order_bps',
  'delivery_rate_bps',
  'returned',
  'sales_paisa',
  'commission_paisa',
  'back_per_taka_x100',
];

/** A8: sortable, sales first by default; missing values sort last either way. */
export function sortCreators(rows: readonly CreatorRow[], key: SortKey, desc = true): CreatorRow[] {
  return [...rows].sort((a, b) => {
    if (key === 'name') return desc ? b.name.localeCompare(a.name) : a.name.localeCompare(b.name);
    const x = a[key] as number | null;
    const y = b[key] as number | null;
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return desc ? y - x : x - y;
  });
}

/** The biggest heatmap cell, for the chart's text summary. */
export function busiestCell(cells: number[][]): { weekday: number; slot: number; orders: number } | null {
  let best: { weekday: number; slot: number; orders: number } | null = null;
  cells.forEach((row, slot) =>
    row.forEach((orders, weekday) => {
      if (orders > 0 && (!best || orders > best.orders)) best = { weekday, slot, orders };
    }),
  );
  return best;
}

// ------------------------------------------------------------------ strings ---

export const analyticsEn = {
  'an.title': 'Analytics',
  'an.pf.FACEBOOK': 'Facebook',
  'an.pf.TIKTOK': 'TikTok',
  'an.pf.INSTAGRAM': 'Instagram',
  'an.pf.YOUTUBE': 'YouTube',
  'an.pf.OTHER': 'Other',
  'an.seeAll': 'See all →',
} as const;

export type AnalyticsKey = keyof typeof analyticsEn;

export const analyticsBn: Record<AnalyticsKey, string> = {
  'an.title': 'হিসাব',
  'an.pf.FACEBOOK': 'ফেসবুক',
  'an.pf.TIKTOK': 'টিকটক',
  'an.pf.INSTAGRAM': 'ইনস্টাগ্রাম',
  'an.pf.YOUTUBE': 'ইউটিউব',
  'an.pf.OTHER': 'অন্যান্য',
  'an.seeAll': 'সব দেখুন →',
};
