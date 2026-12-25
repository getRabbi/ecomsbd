/**
 * Seller Analytics (ANALYTICS_PROMPT A1–A16): the page's types, its EN/BN strings and the
 * pure helpers behind it. The API (`/market/seller/analytics`) counts with one set of
 * definitions (A2); this file only words and arranges what it returns. Real numbers only:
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

export type ChartMetric = 'orders' | 'sales' | 'commission';
export const CHART_METRICS: readonly ChartMetric[] = ['orders', 'sales', 'commission'];
export type SplitTab = 'platform' | 'method' | 'district';
export const SPLIT_TABS: readonly SplitTab[] = ['platform', 'method', 'district'];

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

export function analyticsHref(days: Period, listing?: string | null): string {
  const q = new URLSearchParams();
  if (days !== DEFAULT_PERIOD) q.set('days', String(days));
  if (listing) q.set('listing', listing);
  const s = q.toString();
  return s ? `/analytics?${s}` : '/analytics';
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

export function pct(bps: number | null | undefined): string {
  return bps == null ? '—' : `${Math.round(bps / 100)}%`;
}

/** "৳3.20" from the API's ×100 value. */
export function backPerTaka(x100: number | null | undefined): string {
  return x100 == null ? '—' : `৳${(x100 / 100).toFixed(2)}`;
}

/** The change line: "New", "+12%", "−3 pts" or nothing. */
export function changeText(c: Change | undefined, locale: 'en' | 'bn'): string {
  if (!c) return '';
  if (c.new) return locale === 'bn' ? 'নতুন' : 'New';
  if (c.points != null) {
    if (c.points === 0) return '';
    const sign = c.points > 0 ? '+' : '−';
    return locale === 'bn' ? `${sign}${Math.abs(c.points)} পয়েন্ট` : `${sign}${Math.abs(c.points)} pts`;
  }
  if (c.pct == null || c.pct === 0) return '';
  return `${c.pct > 0 ? '+' : '−'}${Math.abs(c.pct)}%`;
}

export function changeTone(c: Change | undefined): 'good' | 'bad' | 'neutral' {
  if (!c || c.good == null) return 'neutral';
  return c.good ? 'good' : 'bad';
}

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

/** A9: which quadrant a creator is in (orders vs the median, rate vs 85 %). */
export function quadrant(row: Pick<CreatorRow, 'orders' | 'delivery_rate_bps'>, median: number | null): Quality | 'QUIET' {
  if (row.orders < 5 || row.delivery_rate_bps == null) return 'TOO_EARLY';
  const many = median != null && row.orders >= median;
  if (row.delivery_rate_bps >= 8500) return many ? 'STAR' : 'PROMISING';
  return many ? 'CHECK_RETURNS' : 'QUIET';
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

/** A14: the empty state's next step: a listing first, then invites, then sharing. */
export function nextEmptyStep(hasListing: boolean, hasInvites: boolean): 0 | 1 | 2 {
  if (!hasListing) return 0;
  return hasInvites ? 2 : 1;
}

/** A4: where an insight's action goes. */
export function insightHref(insight: Insight, days: Period): string | null {
  const a = insight.action;
  switch (a.kind) {
    case 'PERIOD':
      return analyticsHref(readPeriod(String(a.days ?? 90)));
    case 'INVITE_SIMILAR':
    case 'INVITE_ANOTHER':
      return '/creators/explore';
    case 'MESSAGE':
    case 'MESSAGE_CREATORS':
      return '/creators/inbox';
    case 'OPEN_CREATOR':
      return a.creator_tenant_id ? `${analyticsHref(days)}${days === DEFAULT_PERIOD ? '?' : '&'}creator=${a.creator_tenant_id}` : null;
    default:
      return null;
  }
}

// ------------------------------------------------------------------ strings ---

export const analyticsEn = {
  'an.title': 'Analytics',
  'an.subtitle': 'What your creators bring you. Only delivered orders count as sales.',
  'an.period': '{n} days',
  'an.periodLabel': 'Period',
  'an.listing': 'Listing',
  'an.allListings': 'All listings',
  'an.csv': 'Download CSV',
  'an.cached': 'Updated a few minutes ago',
  'an.short': 'The short answer',
  'an.shortHint': 'Worked out from your real orders. A line shows only when there are enough orders behind it.',
  'an.periodLine': '{from} – {to}',
  'an.ins.TOO_FEW': 'Only {orders} creator orders in this period: too few for a clear answer yet.',
  'an.ins.TOO_FEW.action': 'See {days} days',
  'an.ins.TOP_SHARE': '{creator} brought {share_pct}% of your creator sales.',
  'an.ins.TOP_SHARE.action': 'Invite similar creators',
  'an.ins.CODE_VS_LINK': 'Orders by {better} were delivered more: codes {code_rate_pct}%, links {link_rate_pct}%.',
  'an.ins.CODE_VS_LINK.action': 'Add it to your brief',
  'an.ins.BEST_TIME': 'Your buyers order most on {weekday}, {slot}.',
  'an.ins.BEST_TIME.action': 'Tell your creators',
  'an.ins.DISTRICT_RETURNS': '{district} delivers {rate_pct}% against your {average_pct}% average.',
  'an.ins.DISTRICT_RETURNS.action': 'Try advance payment or another courier there',
  'an.ins.CREATOR_CHECK': "{creator}'s orders were delivered {rate_pct}% of the time.",
  'an.ins.CREATOR_CHECK.action': 'Open the creator',
  'an.ins.CREATOR_QUIET': '{creator} has brought no orders in {days} days.',
  'an.ins.CREATOR_QUIET.action': 'Message',
  'an.ins.RISING': '{creator} is rising: orders up {pct}%.',
  'an.ins.RISING.action': 'Invite to another deal',
  'an.by.CODE': 'code',
  'an.by.LINK': 'link',
  'an.kpi.sales_paisa': 'Sales from creators',
  'an.kpi.delivered': 'Delivered orders',
  'an.kpi.delivery_rate_bps': 'Delivery rate',
  'an.kpi.commission_paisa': 'Commission',
  'an.kpi.back_per_taka_x100': 'Back per ৳1 of commission',
  'an.kpi.cost_per_delivered_paisa': 'Cost per delivered order',
  'an.kpi.onWay': '{n} on the way',
  'an.kpi.other': 'Your other orders: {pct}',
  'an.kpi.paidDue': '{paid} paid · {due} due',
  'an.vsPrev': 'vs the previous {n} days',
  'an.change.new': 'New',
  'an.change.pts': '{sign}{n} pts',
  'an.chart.orders': 'Orders',
  'an.chart.sales': 'Sales',
  'an.chart.commission': 'Commission',
  'an.chart.delivered': 'Delivered',
  'an.chart.returned': 'Returned',
  'an.chart.onWay': 'On the way',
  'an.chart.summary': '{n} bars. Highest: {label} with {value}.',
  'an.chart.none': 'No orders in this period.',
  'an.funnel': 'From click to delivery',
  'an.funnel.people': 'People who clicked',
  'an.funnel.orders': 'Orders',
  'an.funnel.ordersNote': '{pct} of people · codes count without a click',
  'an.funnel.delivered': 'Delivered',
  'an.funnel.deliveredNote': '{pct} of finished orders',
  'an.funnel.returned': 'Returned',
  'an.funnel.returnedNote': 'no commission on these',
  'an.funnel.bots': '{bots} bot clicks and {previews} link previews were left out.',
  'an.funnel.since': 'Clicks are kept for a limited time: counted since {date}.',
  'an.creators': 'Your creators',
  'an.creatorsHint': 'Click a column to sort · click a creator for details',
  'an.col.name': 'Creator',
  'an.col.posts': 'Posts',
  'an.col.clicks': 'Clicks',
  'an.col.orders': 'Orders',
  'an.col.click_to_order_bps': 'Click → order',
  'an.col.delivery_rate_bps': 'Delivered',
  'an.col.returned': 'Returned',
  'an.col.sales_paisa': 'Sales',
  'an.col.commission_paisa': 'Commission',
  'an.col.back_per_taka_x100': '৳ back per ৳1',
  'an.code': 'code {code}',
  'an.q.TOO_EARLY': 'Too early',
  'an.q.CHECK_RETURNS': 'Check returns',
  'an.q.STAR': 'Star',
  'an.q.PROMISING': 'Promising',
  'an.q.STEADY': 'Steady',
  'an.q.QUIET': 'Quiet',
  'an.panel': '{name}: posts and orders',
  'an.panel.close': 'Close',
  'an.panel.posted': '▲ = a post they added',
  'an.panel.ago': '30 days ago',
  'an.panel.today': 'Today',
  'an.panel.story': 'The {platform} post on {date} brought {orders} orders in {days} days.',
  'an.panel.districts': 'Their buyers live in',
  'an.panel.how': 'How their orders came',
  'an.panel.rating': 'Rating you gave them',
  'an.panel.message': 'Message',
  'an.panel.invite': 'Invite to another deal',
  'an.panel.orders': 'See their orders',
  'an.panel.summary': '{orders} orders in 30 days, on {posts} days with a post.',
  'an.quad': 'Who to give more to',
  'an.quadHint': 'Across: how many orders. Up: how many of them were delivered. A bigger circle means more commission.',
  'an.quad.PROMISING': 'Promising · give them more',
  'an.quad.STAR': 'Stars · keep them happy',
  'an.quad.QUIET': 'Quiet · nudge or let go',
  'an.quad.CHECK_RETURNS': 'Check returns · ask why',
  'an.quad.early': 'Creators with fewer than 5 orders show as an empty circle: too early to judge.',
  'an.quad.summary': '{stars} stars, {promising} promising, {check} to check, {quiet} quiet, {early} too early.',
  'an.where': 'Where sales come from',
  'an.tab.platform': 'Platform',
  'an.tab.method': 'How',
  'an.tab.district': 'District',
  'an.pf.FACEBOOK': 'Facebook',
  'an.pf.TIKTOK': 'TikTok',
  'an.pf.INSTAGRAM': 'Instagram',
  'an.pf.YOUTUBE': 'YouTube',
  'an.pf.OTHER': 'Other',
  'an.m.CODE': 'Code',
  'an.m.LINK': 'Link',
  'an.m.SELLER_TAG': 'Added by you',
  'an.m.CLAIM': 'Creator claim approved',
  'an.d.OTHERS': 'Others',
  'an.splitNote': 'Orders from {district} are delivered {rate_pct}% of the time: ask for an advance there.',
  'an.when': 'When your buyers order',
  'an.whenBest': 'Most orders come on {weekday}, {slot}.',
  'an.whenFew': 'The best time shows from 20 orders.',
  'an.wd.sat': 'Sat',
  'an.wd.sun': 'Sun',
  'an.wd.mon': 'Mon',
  'an.wd.tue': 'Tue',
  'an.wd.wed': 'Wed',
  'an.wd.thu': 'Thu',
  'an.wd.fri': 'Fri',
  'an.slot.morning': 'morning (6–12)',
  'an.slot.midday': 'midday (12–4)',
  'an.slot.afternoon': 'afternoon (4–8)',
  'an.slot.evening': 'evening (8–12)',
  'an.slot.night': 'night (12–6)',
  'an.listings': 'Your listings',
  'an.col.listing': 'Listing',
  'an.col.creators': 'Creators',
  'an.say': 'What creators say about you',
  'an.say.rating': '★ {rating} from {n} {n|review|reviews} · creators see this on your shop',
  'an.say.statements': 'Statements paid on time: {on} of {total}',
  'an.say.reply': 'You answer creators in about {time}',
  'an.say.disputes': 'Order disputes: {total} · {solved} solved',
  'an.say.minutes': '{n} min',
  'an.say.hours': '{n} {n|hour|hours}',
  'an.empty.title': 'Your analytics start with your first creator order',
  'an.empty.body':
    'As soon as a creator brings an order, this page shows who sells, what each taka of commission brings back, and when your buyers order. We never show made-up numbers.',
  'an.empty.step0': 'Post a listing',
  'an.empty.step1': 'Invite 5 creators who sell your kind of product',
  'an.empty.step2': "Share your deal page on your shop's page",
  'an.empty.done': 'Done',
  'an.empty.next': 'Next',
  'an.empty.then': 'Then',
  'an.empty.cta': 'Find creators',
  'an.empty.outline': 'Will appear here: {what}',
  'an.noData': 'No creator orders in this period.',
  'an.homeCard': 'How creators are doing',
  'an.seeAll': 'See all →',
} as const;

export type AnalyticsKey = keyof typeof analyticsEn;

export const analyticsBn: Record<AnalyticsKey, string> = {
  'an.title': 'অ্যানালিটিক্স',
  'an.subtitle': 'ক্রিয়েটররা আপনাকে কী এনে দেন। শুধু ডেলিভারি হওয়া অর্ডারই বিক্রি হিসেবে গোনা হয়।',
  'an.period': '{n} দিন',
  'an.periodLabel': 'সময়',
  'an.listing': 'লিস্টিং',
  'an.allListings': 'সব লিস্টিং',
  'an.csv': 'CSV ডাউনলোড',
  'an.cached': 'কয়েক মিনিট আগে হালনাগাদ',
  'an.short': 'সংক্ষেপে উত্তর',
  'an.shortHint': 'আপনার আসল অর্ডার থেকে হিসাব। পেছনে যথেষ্ট অর্ডার থাকলেই একটি লাইন দেখায়।',
  'an.periodLine': '{from} – {to}',
  'an.ins.TOO_FEW': 'এই সময়ে মাত্র {orders}টি ক্রিয়েটর অর্ডার: পরিষ্কার উত্তরের জন্য এখনো কম।',
  'an.ins.TOO_FEW.action': '{days} দিন দেখুন',
  'an.ins.TOP_SHARE': 'আপনার ক্রিয়েটর বিক্রির {share_pct}% এনেছেন {creator}।',
  'an.ins.TOP_SHARE.action': 'এমন আরও ক্রিয়েটর আমন্ত্রণ করুন',
  'an.ins.CODE_VS_LINK': '{better} দিয়ে আসা অর্ডার বেশি ডেলিভারি হয়েছে: কোড {code_rate_pct}%, লিংক {link_rate_pct}%।',
  'an.ins.CODE_VS_LINK.action': 'ব্রিফে যোগ করুন',
  'an.ins.BEST_TIME': 'আপনার ক্রেতারা সবচেয়ে বেশি অর্ডার করেন {weekday}, {slot}।',
  'an.ins.BEST_TIME.action': 'ক্রিয়েটরদের জানান',
  'an.ins.DISTRICT_RETURNS': '{district}-এ ডেলিভারি {rate_pct}%, আপনার গড় {average_pct}%।',
  'an.ins.DISTRICT_RETURNS.action': 'সেখানে অগ্রিম বা অন্য কুরিয়ার চেষ্টা করুন',
  'an.ins.CREATOR_CHECK': '{creator}-এর অর্ডার {rate_pct}% ডেলিভারি হয়েছে।',
  'an.ins.CREATOR_CHECK.action': 'ক্রিয়েটর খুলুন',
  'an.ins.CREATOR_QUIET': '{creator} {days} দিন কোনো অর্ডার আনেননি।',
  'an.ins.CREATOR_QUIET.action': 'মেসেজ',
  'an.ins.RISING': '{creator} এগোচ্ছেন: অর্ডার {pct}% বেড়েছে।',
  'an.ins.RISING.action': 'আরেকটি ডিলে আমন্ত্রণ',
  'an.by.CODE': 'কোড',
  'an.by.LINK': 'লিংক',
  'an.kpi.sales_paisa': 'ক্রিয়েটরদের বিক্রি',
  'an.kpi.delivered': 'ডেলিভারি হওয়া অর্ডার',
  'an.kpi.delivery_rate_bps': 'ডেলিভারি হার',
  'an.kpi.commission_paisa': 'কমিশন',
  'an.kpi.back_per_taka_x100': '৳১ কমিশনে ফেরত',
  'an.kpi.cost_per_delivered_paisa': 'প্রতি ডেলিভারি অর্ডারে খরচ',
  'an.kpi.onWay': '{n}টি পথে',
  'an.kpi.other': 'আপনার অন্য অর্ডার: {pct}',
  'an.kpi.paidDue': '{paid} পরিশোধিত · {due} বাকি',
  'an.vsPrev': 'আগের {n} দিনের তুলনায়',
  'an.change.new': 'নতুন',
  'an.change.pts': '{sign}{n} পয়েন্ট',
  'an.chart.orders': 'অর্ডার',
  'an.chart.sales': 'বিক্রি',
  'an.chart.commission': 'কমিশন',
  'an.chart.delivered': 'ডেলিভারি',
  'an.chart.returned': 'ফেরত',
  'an.chart.onWay': 'পথে',
  'an.chart.summary': '{n}টি বার। সর্বোচ্চ: {label}, {value}।',
  'an.chart.none': 'এই সময়ে কোনো অর্ডার নেই।',
  'an.funnel': 'ক্লিক থেকে ডেলিভারি',
  'an.funnel.people': 'যাঁরা ক্লিক করেছেন',
  'an.funnel.orders': 'অর্ডার',
  'an.funnel.ordersNote': 'মানুষের {pct} · ক্লিক ছাড়াও কোড গোনা হয়',
  'an.funnel.delivered': 'ডেলিভারি',
  'an.funnel.deliveredNote': 'শেষ হওয়া অর্ডারের {pct}',
  'an.funnel.returned': 'ফেরত',
  'an.funnel.returnedNote': 'এগুলোর কমিশন নেই',
  'an.funnel.bots': '{bots}টি বট ক্লিক ও {previews}টি লিংক প্রিভিউ বাদ দেওয়া হয়েছে।',
  'an.funnel.since': 'ক্লিক নির্দিষ্ট সময় রাখা হয়: {date} থেকে গোনা।',
  'an.creators': 'আপনার ক্রিয়েটর',
  'an.creatorsHint': 'সাজাতে কলামে ক্লিক করুন · বিস্তারিত দেখতে ক্রিয়েটরে ক্লিক করুন',
  'an.col.name': 'ক্রিয়েটর',
  'an.col.posts': 'পোস্ট',
  'an.col.clicks': 'ক্লিক',
  'an.col.orders': 'অর্ডার',
  'an.col.click_to_order_bps': 'ক্লিক → অর্ডার',
  'an.col.delivery_rate_bps': 'ডেলিভারি',
  'an.col.returned': 'ফেরত',
  'an.col.sales_paisa': 'বিক্রি',
  'an.col.commission_paisa': 'কমিশন',
  'an.col.back_per_taka_x100': '৳১-এ ফেরত',
  'an.code': 'কোড {code}',
  'an.q.TOO_EARLY': 'এখনই বলা যায় না',
  'an.q.CHECK_RETURNS': 'ফেরত দেখুন',
  'an.q.STAR': 'স্টার',
  'an.q.PROMISING': 'সম্ভাবনাময়',
  'an.q.STEADY': 'স্থির',
  'an.q.QUIET': 'চুপচাপ',
  'an.panel': '{name}: পোস্ট ও অর্ডার',
  'an.panel.close': 'বন্ধ',
  'an.panel.posted': '▲ = তাঁর যোগ করা পোস্ট',
  'an.panel.ago': '৩০ দিন আগে',
  'an.panel.today': 'আজ',
  'an.panel.story': '{date}-এর {platform} পোস্ট {days} দিনে {orders}টি অর্ডার এনেছে।',
  'an.panel.districts': 'তাঁর ক্রেতারা থাকেন',
  'an.panel.how': 'তাঁর অর্ডার যেভাবে এসেছে',
  'an.panel.rating': 'আপনার দেওয়া রেটিং',
  'an.panel.message': 'মেসেজ',
  'an.panel.invite': 'আরেকটি ডিলে আমন্ত্রণ',
  'an.panel.orders': 'তাঁর অর্ডার দেখুন',
  'an.panel.summary': '৩০ দিনে {orders}টি অর্ডার, {posts} দিনে পোস্ট ছিল।',
  'an.quad': 'কাকে আরও দেবেন',
  'an.quadHint': 'পাশে: কত অর্ডার। ওপরে: তার কতটা ডেলিভারি হয়েছে। বড় বৃত্ত মানে বেশি কমিশন।',
  'an.quad.PROMISING': 'সম্ভাবনাময় · আরও দিন',
  'an.quad.STAR': 'স্টার · খুশি রাখুন',
  'an.quad.QUIET': 'চুপচাপ · মনে করিয়ে দিন বা ছেড়ে দিন',
  'an.quad.CHECK_RETURNS': 'ফেরত দেখুন · কারণ জিজ্ঞেস করুন',
  'an.quad.early': '৫টির কম অর্ডারের ক্রিয়েটর ফাঁকা বৃত্ত: বিচার করার সময় হয়নি।',
  'an.quad.summary': '{stars} স্টার, {promising} সম্ভাবনাময়, {check} দেখার মতো, {quiet} চুপচাপ, {early} এখনই বলা যায় না।',
  'an.where': 'বিক্রি কোথা থেকে আসে',
  'an.tab.platform': 'প্ল্যাটফর্ম',
  'an.tab.method': 'কীভাবে',
  'an.tab.district': 'জেলা',
  'an.pf.FACEBOOK': 'ফেসবুক',
  'an.pf.TIKTOK': 'টিকটক',
  'an.pf.INSTAGRAM': 'ইনস্টাগ্রাম',
  'an.pf.YOUTUBE': 'ইউটিউব',
  'an.pf.OTHER': 'অন্যান্য',
  'an.m.CODE': 'কোড',
  'an.m.LINK': 'লিংক',
  'an.m.SELLER_TAG': 'আপনি যোগ করেছেন',
  'an.m.CLAIM': 'ক্রিয়েটরের দাবি অনুমোদিত',
  'an.d.OTHERS': 'অন্যান্য',
  'an.splitNote': '{district}-এর অর্ডার {rate_pct}% ডেলিভারি হয়: সেখানে অগ্রিম চান।',
  'an.when': 'ক্রেতারা কখন অর্ডার করেন',
  'an.whenBest': 'সবচেয়ে বেশি অর্ডার আসে {weekday}, {slot}।',
  'an.whenFew': '২০টি অর্ডার হলে সেরা সময় দেখাবে।',
  'an.wd.sat': 'শনি',
  'an.wd.sun': 'রবি',
  'an.wd.mon': 'সোম',
  'an.wd.tue': 'মঙ্গল',
  'an.wd.wed': 'বুধ',
  'an.wd.thu': 'বৃহঃ',
  'an.wd.fri': 'শুক্র',
  'an.slot.morning': 'সকাল (৬–১২)',
  'an.slot.midday': 'দুপুর (১২–৪)',
  'an.slot.afternoon': 'বিকেল (৪–৮)',
  'an.slot.evening': 'সন্ধ্যা-রাত (৮–১২)',
  'an.slot.night': 'গভীর রাত (১২–৬)',
  'an.listings': 'আপনার লিস্টিং',
  'an.col.listing': 'লিস্টিং',
  'an.col.creators': 'ক্রিয়েটর',
  'an.say': 'ক্রিয়েটররা আপনার সম্পর্কে যা বলেন',
  'an.say.rating': '★ {rating}, {n}টি রিভিউ থেকে · ক্রিয়েটররা এটি আপনার শপে দেখেন',
  'an.say.statements': 'সময়মতো পরিশোধিত স্টেটমেন্ট: {total}টির মধ্যে {on}টি',
  'an.say.reply': 'আপনি ক্রিয়েটরদের উত্তর দেন প্রায় {time}-এ',
  'an.say.disputes': 'অর্ডার বিরোধ: {total} · {solved}টি মীমাংসিত',
  'an.say.minutes': '{n} মিনিট',
  'an.say.hours': '{n} ঘণ্টা',
  'an.empty.title': 'প্রথম ক্রিয়েটর অর্ডার থেকেই আপনার অ্যানালিটিক্স শুরু',
  'an.empty.body':
    'কোনো ক্রিয়েটর অর্ডার আনলেই এই পেজ দেখাবে কে বিক্রি করেন, প্রতি টাকা কমিশনে কত ফেরত আসে, আর ক্রেতারা কখন অর্ডার করেন। আমরা কখনো বানানো সংখ্যা দেখাই না।',
  'an.empty.step0': 'একটি লিস্টিং দিন',
  'an.empty.step1': 'আপনার ধরনের পণ্য বিক্রি করেন এমন ৫ জন ক্রিয়েটর আমন্ত্রণ করুন',
  'an.empty.step2': 'আপনার শপের পেজে ডিল পেজ শেয়ার করুন',
  'an.empty.done': 'সম্পন্ন',
  'an.empty.next': 'এরপর',
  'an.empty.then': 'তারপর',
  'an.empty.cta': 'ক্রিয়েটর খুঁজুন',
  'an.empty.outline': 'এখানে আসবে: {what}',
  'an.noData': 'এই সময়ে কোনো ক্রিয়েটর অর্ডার নেই।',
  'an.homeCard': 'ক্রিয়েটররা কেমন করছেন',
  'an.seeAll': 'সব দেখুন →',
};
