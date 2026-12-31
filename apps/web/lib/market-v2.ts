/**
 * Marketplace V2 on the web: the shapes of Today, the five matches, the sold videos, the
 * budget and compare reads, one creator model for every card, and the pure helpers. All
 * words are in `market-v2-strings.ts`. No fee, sum or percentage is made here: prices with
 * the fee in them come from the API (D5).
 */

import type { ChannelProfile, ChannelStat, HireTerms, RatePackage } from './channel';
import { inDigits, toBnDigits } from './digits.ts';
import type { DiscoveryItem, ReasonChip } from './discovery';
import type { DealQuote } from './fees';
import type { CompareCard, ExploreCard, WithYou } from './hire-explore';
import type { Reason, SellerFeedItem } from './seller-feed';

export type T = (key: string, vars?: Record<string, string | number>) => string;

// ------------------------------------------------------------------- API shapes ---

export interface Face {
  side: 'SELLER' | 'CREATOR';
  id: string;
  handle: string | null;
  name: string;
  image_url: string | null;
  category: string | null;
  hire_open: boolean;
}

export type TodayAttachment =
  | ({ type: 'PACKAGE'; price_paisa: number | null } & RatePackage)
  | {
      type: 'LISTING';
      id: string;
      slug: string;
      title_en: string;
      title_bn: string | null;
      per_delivered_paisa: number | null;
      commission: Record<string, unknown>;
    };

export interface TodayCard {
  id: string;
  source: 'POST' | 'AUTO';
  kind: string;
  /** Automatic cards carry no words: the page writes them (`cardWords`). */
  line: string | null;
  text: string | null;
  params: Record<string, unknown>;
  image_url: string | null;
  at: string;
  expires_at: string | null;
  by: Face;
  attachment: TodayAttachment | null;
  mine: boolean;
  state: string | null;
}

export interface ReviewLine {
  text: string;
  stars: number;
  month: string;
  author_kind: { side: 'SELLER' | 'CREATOR'; category: string | null };
}

/** A creator as the matching feeds send them (`creator_cards.py`). */
export interface FeedCreator {
  creator_tenant_id: string;
  handle: string;
  listed?: boolean;
  name: string;
  avatar_url: string | null;
  level: number;
  niches: string[];
  audience_districts: string[];
  channels: { platform: string; followers: number; verified: boolean }[];
  stats?: ChannelStat[];
  median_views?: number | null;
  rate_from_paisa?: number | null;
  prices?: Record<string, number>;
  availability?: { status: string; until: string | null } | null;
  hire_open?: boolean;
  delivered_band?: string | null;
  arrive_bps?: number | null;
  on_time_bps?: number | null;
  badges?: string[];
  rating_avg?: string | null;
  reviews?: number;
  review?: ReviewLine | null;
}

export interface MatchItem {
  creator: FeedCreator;
  invite_listing_id: string | null;
  kind: string;
  params: Record<string, unknown>;
  why: Reason[];
  request_id: string;
  following: boolean;
  saved: boolean;
  passed: boolean;
  invited: boolean;
}

export interface Matches {
  next_at: string;
  event_surface: string;
  items: MatchItem[];
}

export interface SoldVideo {
  creator: Face;
  platform: string;
  band: string;
  days: number;
  posted_at: string;
  rate_from_paisa: number | null;
}

/** The shop behind a deal; `null` in a deal: its profile is not open to creators. */
export interface DealShop {
  id: string;
  city: string | null;
  category: string | null;
  rating_avg?: string | null;
  reviews?: number;
}

/** A deal as every list of the creator side sends it. */
export type DealFields = Pick<
  DiscoveryItem,
  'id' | 'slug' | 'title_en' | 'title_bn' | 'category' | 'display_price_paisa' | 'per_delivered_paisa' | 'image_urls' | 'seller_name' | 'badges' | 'deal_mode'
> & { commission?: Record<string, unknown> };

export interface DealMatch {
  deal: DealFields;
  shop: DealShop | null;
  reason_chips: ReasonChip[];
  request_id: string;
  saved: boolean;
  passed: boolean;
  taken: boolean;
}

/** The creator's own matches of the day: deals. */
export interface DealMatches {
  next_at: string;
  event_surface: string;
  items: DealMatch[];
}

/** `GET /market/today`; a shop gets creators as its matches, a creator deals. */
export interface TodayAnswer<M = Matches> {
  enabled: boolean;
  can_post: boolean;
  kinds: string[];
  max_live: number;
  cards: TodayCard[];
  matches?: M | null;
  sold?: SoldVideo[];
}

/** `GET /creators/budget?amount_paisa=`. */
export interface BudgetAnswer {
  budget_paisa: number;
  items: { creator: ExploreCard; package: RatePackage; median_views: number | null; quote: DealQuote }[];
}

/** `GET /creators/price-range?format=`. */
export interface PriceRange {
  status: 'OK' | 'NOT_ENOUGH_DATA';
  basis: 'VIEWS' | 'PRICES' | null;
  niche: string | null;
  low_paisa: number | null;
  mid_paisa: number | null;
  high_paisa: number | null;
}

// ------------------------------------------------------------- one creator model ---

/** What a creator card shows, from whichever read brought the creator. */
export interface CreatorModel {
  handle: string;
  /** Only the matching feeds send it; their actions need it. */
  tenantId: string | null;
  name: string;
  photo: string | null;
  level: number;
  niches: string[];
  districts: string[];
  platform: string | null;
  followers: number | null;
  views: number | null;
  engagementBps: number | null;
  verified: boolean;
  prices: Record<string, number>;
  fromPaisa: number | null;
  hireOpen: boolean;
  band: string | null;
  /** The share of orders that arrive. */
  arriveBps: number | null;
  onTimeBps: number | null;
  rating: string | null;
  reviews: number;
  review: ReviewLine | null;
}

const proven = (source: string) => source === 'L1' || source === 'L2';

/** The channel a card leads with: a checked one first, then the most usual views. */
export function mainStat(stats: ChannelStat[] | undefined): ChannelStat | null {
  return (
    [...(stats ?? [])].sort(
      (a, b) =>
        Number(proven(b.source)) - Number(proven(a.source)) ||
        (b.median_views ?? -1) - (a.median_views ?? -1) ||
        (b.followers ?? 0) - (a.followers ?? 0),
    )[0] ?? null
  );
}

export function fromFeed(c: FeedCreator): CreatorModel {
  const stat = mainStat(c.stats);
  const channel = [...(c.channels ?? [])].sort((a, b) => b.followers - a.followers)[0];
  return {
    handle: c.handle,
    tenantId: c.creator_tenant_id,
    name: c.name,
    photo: c.avatar_url,
    level: c.level,
    niches: c.niches,
    districts: c.audience_districts ?? [],
    platform: stat?.platform ?? channel?.platform ?? null,
    followers: stat ? stat.followers : channel?.followers || null,
    views: stat?.median_views ?? null,
    engagementBps: stat?.engagement_bps ?? null,
    verified: stat ? proven(stat.source) : Boolean(channel?.verified),
    prices: c.prices ?? {},
    fromPaisa: c.rate_from_paisa ?? null,
    hireOpen: Boolean(c.hire_open),
    band: c.delivered_band ?? null,
    arriveBps: c.arrive_bps ?? null,
    onTimeBps: c.on_time_bps ?? null,
    rating: c.rating_avg ?? null,
    reviews: c.reviews ?? 0,
    review: c.review ?? null,
  };
}

export function fromExplore(c: ExploreCard): CreatorModel {
  const stat = mainStat(c.stats);
  return {
    handle: c.handle,
    tenantId: c.creator_tenant_id ?? null,
    name: c.display_name,
    photo: c.avatar_urls[0] ?? null,
    level: c.level,
    niches: c.niches,
    districts: c.districts ?? [],
    platform: stat?.platform ?? null,
    followers: stat?.followers ?? null,
    views: stat?.median_views ?? null,
    engagementBps: stat?.engagement_bps ?? null,
    verified: stat ? proven(stat.source) : false,
    prices: c.prices ?? {},
    fromPaisa: c.rate_from_paisa,
    hireOpen: Boolean(c.hire_open),
    band: c.delivered_band,
    arriveBps: c.arrive_bps ?? null,
    onTimeBps: c.on_time_bps ?? null,
    rating: c.rating_avg ?? null,
    reviews: c.reviews ?? 0,
    review: c.review ?? null,
  };
}

/** The creator behind a Today card: only who they are, the card itself says the rest. */
export function fromFace(face: Face): CreatorModel {
  return {
    handle: face.handle ?? '',
    tenantId: face.id,
    name: face.name,
    photo: face.image_url,
    level: 1,
    niches: face.category ? [face.category] : [],
    districts: [],
    platform: null,
    followers: null,
    views: null,
    engagementBps: null,
    verified: false,
    prices: {},
    fromPaisa: null,
    hireOpen: face.hire_open,
    band: null,
    arriveBps: null,
    onTimeBps: null,
    rating: null,
    reviews: 0,
    review: null,
  };
}

export const firstName = (name: string): string => name.trim().split(/\s+/)[0] || name;

// -------------------------------------------------------------------- platforms ---

export type PlatformKey = 'facebook' | 'youtube' | 'tiktok' | 'instagram' | 'other';

/** The reads say `facebook_page`, `FACEBOOK_PAGE` or `FACEBOOK`: one platform for the reader. */
export function platformKey(code: string | null | undefined): PlatformKey {
  const name = (code ?? '').toLowerCase();
  return (['facebook', 'youtube', 'tiktok', 'instagram'] as const).find((key) => name.startsWith(key)) ?? 'other';
}

/** Platform names stay in English letters in both languages (D12); unknown: no name. */
export function platformLabel(code: string | null | undefined): string {
  return { facebook: 'Facebook', youtube: 'YouTube', tiktok: 'TikTok', instagram: 'Instagram', other: '' }[platformKey(code)];
}

// ---------------------------------------------------------------------- numbers ---

const trim = (n: number, digits: number) => n.toFixed(digits).replace(/\.?0+$/, '');

/** 128,400 → "128.4K" · "১.২৮ লাখ"; 42,600 → "42.6K" · "৪২.৬ হাজার". */
export function shortCount(n: number, locale: string): string {
  if (locale === 'bn') {
    const text =
      n >= 1e7 ? `${trim(n / 1e7, 2)} কোটি` : n >= 1e5 ? `${trim(n / 1e5, 2)} লাখ` : n >= 1e3 ? `${trim(n / 1e3, 1)} হাজার` : String(n);
    return toBnDigits(text);
  }
  // 999,950 and up would round to "1000K".
  if (n >= 999_950) return `${trim(n / 1e6, 1)}M`;
  if (n >= 1e3) return `${trim(n / 1e3, 1)}K`;
  return String(n);
}

// ----------------------------------------------------------------------- prices ---

/** The formats of the tiles, in the design's order. */
export const TILE_FORMATS = ['SHORT_VIDEO', 'DEDICATED_VIDEO', 'STORY_SET', 'LIVE_SELLING'] as const;
export const COMMISSION_ONLY = 'COMMISSION_ONLY';

export type ShownPrice = { format: string | null; paisa: number } | { format: string; paisa: null } | null;

/**
 * What the price box of a card says. A format was picked: its price, or that this creator
 * does not offer it. Else the Reel price, else the cheapest one. No price at all: no box.
 */
export function shownPrice(c: Pick<CreatorModel, 'prices' | 'fromPaisa'>, format?: string | null): ShownPrice {
  const offered = Object.entries(c.prices).sort((a, b) => a[1] - b[1]);
  if (format) {
    const paisa = c.prices[format];
    if (paisa !== undefined) return { format, paisa };
    return offered.length || c.fromPaisa !== null ? { format, paisa: null } : null;
  }
  const reel = c.prices.SHORT_VIDEO;
  if (reel !== undefined) return { format: 'SHORT_VIDEO', paisa: reel };
  if (offered[0]) return { format: offered[0][0], paisa: offered[0][1] };
  return c.fromPaisa !== null ? { format: null, paisa: c.fromPaisa } : null;
}

const paisaOf = (terms: HireTerms, key: string): number => {
  const value = terms[key];
  return typeof value === 'number' ? value : 0;
};

export type PriceBasis = 'TOTAL' | 'VIEWS' | 'CLICKS' | 'DELIVERY';

export interface PackagePrice {
  basis: PriceBasis;
  /** The big number of the row; `null`: a commission, which has no price of its own. */
  paisa: number | null;
  /** What the shop pays the creator at the most, before the fee; 0: nothing up front. */
  fundingPaisa: number;
  /** The most a package paid by views or clicks can cost, before the fee. */
  capPaisa: number | null;
  /** Commission on delivered orders comes on top. */
  plusCommission: boolean;
}

/** One package's price in one shape, for all pricing models (as `funding_paisa` in the API). */
export function packagePrice(terms: HireTerms): PackagePrice {
  const flat = (paisa: number, plus = false): PackagePrice => ({
    basis: 'TOTAL', paisa, fundingPaisa: paisa, capPaisa: null, plusCommission: plus,
  });
  switch (terms.model) {
    case 'FLAT':
      return flat(paisaOf(terms, 'price_paisa'));
    case 'CPM':
    case 'FLAT_PLUS_CPM': {
      const cap = paisaOf(terms, 'cap_paisa');
      return { basis: 'VIEWS', paisa: paisaOf(terms, 'rate_per_1000_paisa'), fundingPaisa: cap, capPaisa: cap, plusCommission: false };
    }
    case 'CPC': {
      const cap = paisaOf(terms, 'cap_paisa');
      return { basis: 'CLICKS', paisa: paisaOf(terms, 'rate_per_click_paisa'), fundingPaisa: cap, capPaisa: cap, plusCommission: false };
    }
    case 'HYBRID':
      return { ...packagePrice(terms.base as HireTerms), plusCommission: true };
    default:
      return { basis: 'DELIVERY', paisa: null, fundingPaisa: 0, capPaisa: null, plusCommission: true };
  }
}

/** Where the price sits in the usual range, 0–100, and what to call it. */
export function fairMark(paisa: number, range: PriceRange | null | undefined): { at: number; word: 'mv.fair.low' | 'mv.fair.ok' | 'mv.fair.high' } | null {
  const { low_paisa: low, high_paisa: high } = range ?? {};
  if (range?.status !== 'OK' || low == null || high == null || high <= low) return null;
  const at = Math.round(((paisa - low) / (high - low)) * 100);
  return { at: Math.min(100, Math.max(0, at)), word: at < 34 ? 'mv.fair.low' : at > 100 ? 'mv.fair.high' : 'mv.fair.ok' };
}

// ------------------------------------------------------------------- budget (D10) ---

export const BUDGET = { min: 1_500, max: 50_000, step: 500, start: 8_000 } as const;

// ------------------------------------------------------------------ Today's cards ---

/** Below this many cards the rail shows only the "Show a new product" tile (and own cards). */
export const RAIL_MIN = 2;
export const LINE_MAX = 60;
export const TEXT_MAX = 140;

/** Own cards first; fewer than two from others say nothing about today. */
export function railCards(cards: TodayCard[]): TodayCard[] {
  const mine = cards.filter((card) => card.mine);
  const others = cards.filter((card) => !card.mine);
  return cards.length < RAIL_MIN ? mine : [...mine, ...others];
}

/** The words of a card: a person's own, or for an automatic card the page's (D8). */
export function cardWords(card: TodayCard, t: T, locale = 'en'): { line: string; text: string } {
  if (card.source !== 'AUTO') return { line: card.line ?? '', text: card.text ?? '' };
  const p = card.params;
  switch (card.kind) {
    case 'SOLD':
      return {
        line: t('mv.auto.SOLD', { band: inDigits(String(p.band ?? ''), locale) }),
        text: platformLabel(String(p.platform ?? ''))
          ? t('mv.auto.SOLD.text', { platform: platformLabel(String(p.platform)), days: Number(p.days ?? 7) })
          : t('mv.auto.SOLD.any', { days: Number(p.days ?? 7) }),
      };
    case 'AVAILABLE':
    case 'NEW_CREATOR':
    case 'NEW_LISTING':
      return { line: t(`mv.auto.${card.kind}`), text: t(`mv.auto.${card.kind}.text`) };
    default:
      return { line: card.line ?? '', text: card.text ?? '' };
  }
}

export function agoText(iso: string, t: T, now: Date = new Date()): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000));
  if (minutes < 60) return minutes < 2 ? t('mv.ago.now') : t('mv.ago.minutes', { n: minutes });
  const hours = Math.floor(minutes / 60);
  return hours < 24 ? t('mv.ago.hours', { n: hours }) : t('mv.ago.days', { n: Math.floor(hours / 24) });
}

const SEEN_KEEP_MS = 14 * 86_400_000;
export const SEEN_KEY = 'mv:today-seen';

/** The cards this device opened: `{id: forget it at}`. Nothing about it is sent anywhere. */
export function readSeen(raw: string | null, now = Date.now()): Record<string, number> {
  try {
    const all = JSON.parse(raw ?? '{}') as Record<string, unknown>;
    return Object.fromEntries(
      Object.entries(all).filter((entry): entry is [string, number] => typeof entry[1] === 'number' && entry[1] > now),
    );
  } catch {
    return {};
  }
}

export function markSeen(raw: string | null, id: string, now = Date.now()): string {
  return JSON.stringify({ ...readSeen(raw, now), [id]: now + SEEN_KEEP_MS });
}

// ----------------------------------------------------------------------- matches ---

/** The match percentage of a card, when the matching gave one. */
export function matchPercent(item: Pick<SellerFeedItem, 'why'> | Pick<MatchItem, 'why'>): number | null {
  const pct = item.why?.find((reason) => reason.code === 'MATCH')?.params.pct;
  return typeof pct === 'number' && pct > 0 ? Math.round(pct) : null;
}

/** "9:00 AM" · "সকাল ৯টা" of the next set, in Dhaka. */
export function nextTime(iso: string, locale: string): string {
  const parts = new Intl.DateTimeFormat('en-GB', { hour: 'numeric', minute: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Dhaka' }).formatToParts(new Date(iso));
  const part = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0);
  const [hour, minute] = [part('hour'), part('minute')];
  const twelve = hour % 12 || 12;
  const tail = minute ? `:${String(minute).padStart(2, '0')}` : '';
  if (locale !== 'bn') return `${twelve}${tail} ${hour < 12 ? 'AM' : 'PM'}`;
  const time = hour < 4 ? 'রাত' : hour < 12 ? 'সকাল' : hour < 16 ? 'দুপুর' : hour < 18 ? 'বিকাল' : 'রাত';
  return toBnDigits(`${time} ${twelve}${tail}${minute ? '' : 'টা'}`);
}

/** Whether the next set still comes today, in Dhaka (before nine in the morning). */
export function nextIsToday(iso: string, now: Date = new Date()): boolean {
  const day = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dhaka' });
  return day.format(new Date(iso)) === day.format(now);
}

/** Up to six niches of the creators on the page, most common first: the chips never lead to an empty list. */
export function nichesOf(creators: { niches: string[] }[], limit = 6): string[] {
  const seen = new Map<string, number>();
  for (const { niches } of creators) for (const niche of niches) seen.set(niche, (seen.get(niche) ?? 0) + 1);
  return [...seen.entries()].sort((a, b) => b[1] - a[1]).slice(0, limit).map(([niche]) => niche);
}

// ----------------------------------------------------------------------- compare ---

export type CompareKey = 'price' | 'followers' | 'views' | 'cpm' | 'arrive' | 'delivered' | 'onTime' | 'rating' | 'engagement';

export interface CompareRow {
  key: CompareKey;
  values: (number | null)[];
  best: boolean[];
}

/** "100+" → 100, only to put the bands in order. */
export const bandFloor = (band: string | null): number | null => (band ? Number.parseInt(band, 10) || null : null);

/**
 * The rows of the comparison. A row nobody has a value for is left out, but never the price:
 * that nobody makes this format is the answer (QA-09). A value all share is no "best", and
 * neither is the only one there is.
 */
export function compareRows(cards: CompareCard[], format: string): CompareRow[] {
  const rows: [CompareKey, 'low' | 'high', (c: CompareCard) => number | null | undefined][] = [
    ['price', 'low', (c) => c.deals?.[format]?.total_paisa],
    ['followers', 'high', (c) => mainStat(c.stats)?.followers],
    ['views', 'high', (c) => c.median_views ?? mainStat(c.stats)?.median_views],
    ['cpm', 'low', (c) => c.deals?.[format]?.per_1000_views_paisa],
    ['arrive', 'high', (c) => c.arrive_bps],
    ['delivered', 'high', (c) => bandFloor(c.delivered_band)],
    ['onTime', 'high', (c) => c.on_time_bps],
    ['rating', 'high', (c) => (c.reviews && c.rating_avg ? Number(c.rating_avg) : null)],
    ['engagement', 'high', (c) => mainStat(c.stats)?.engagement_bps],
  ];
  return rows
    .map(([key, better, read]) => {
      const values = cards.map((c) => read(c) ?? null);
      const known = values.filter((v): v is number => v !== null);
      const top = better === 'low' ? Math.min(...known) : Math.max(...known);
      const differ = new Set(known).size > 1;
      return { key, values, best: values.map((v) => differ && v === top) };
    })
    .filter((row) => row.key === 'price' || row.values.some((v) => v !== null));
}

/**
 * What the price cell of one creator says. `TOTAL`: what this shop pays, the fee in it (৳0 is
 * a price). `RATE`: they make the format, paid by views, clicks or delivery, so there is no
 * total to put in order. `NONE`: they do not offer it.
 */
export type ComparePrice = { kind: 'TOTAL'; paisa: number; packageId: string | null } | { kind: 'RATE'; price: PackagePrice; packageId: string } | { kind: 'NONE' };

export function comparePrice(card: Pick<CompareCard, 'deals' | 'packages'>, format: string): ComparePrice {
  const packages = (card.packages ?? []).filter((pack) => pack.format === format);
  const deal = card.deals?.[format];
  if (deal) {
    const own = packages.find((pack) => pack.terms.model === 'FLAT' && paisaOf(pack.terms, 'price_paisa') === deal.price_paisa);
    return { kind: 'TOTAL', paisa: deal.total_paisa, packageId: own?.id ?? null };
  }
  const pack = packages[0];
  return pack ? { kind: 'RATE', price: packagePrice(pack.terms), packageId: pack.id } : { kind: 'NONE' };
}

/** The formats a comparison can be about: the usual four, then what else these creators offer. */
export function compareFormats(cards: Pick<CompareCard, 'deals' | 'packages'>[], picked: string | null): string[] {
  const offered = cards.flatMap((card) => [...Object.keys(card.deals ?? {}), ...(card.packages ?? []).map((pack) => pack.format)]);
  return [...new Set([...TILE_FORMATS, ...offered, ...(picked ? [picked] : [])])];
}

/** The format a comparison is about: the picked one, else one all of them price, else the first priced. */
export function compareFormat(cards: CompareCard[], picked: string | null): string | null {
  if (picked) return picked;
  const all = cards.map((c) => Object.keys(c.deals ?? {}));
  const shared = (all[0] ?? []).filter((format) => all.every((formats) => formats.includes(format)));
  return ['SHORT_VIDEO', ...shared].find((format) => shared.includes(format)) ?? all.flat()[0] ?? null;
}

// --------------------------------------------------------------- creator profile ---

/**
 * "Book with a small part, see the video, then pay the rest." Off until the payment partner
 * really splits a payment (D4): the design's three steps are drawn only when this is on.
 */
export const PAYMENT_STEPS_OPEN = false;

/** `GET /network/creators/{handle}`. */
export interface CreatorPage {
  handle: string;
  display_name: string;
  bio_en: string | null;
  bio_bn: string | null;
  avatar_urls: string[];
  niches: string[];
  level: number;
  delivered_band: string | null;
  rating: string | null;
  rating_avg?: string | null;
  reviews?: number;
  channel: ChannelProfile | null;
  /** The same card whether or not hiring is on for this creator (absent from an older API). */
  profile?: ChannelProfile | null;
  hire_open?: boolean;
  /** `false`: a test creator, whom the public site never shows (absent from an older API). */
  public_page?: boolean;
  /** Their intro video, while there is one to show (absent from an older API). */
  intro?: { youtube_id: string } | null;
  /** Measured only; `null` under ten finished orders or three jobs (D10). */
  arrive_bps?: number | null;
  arrive_of?: string | null;
  on_time_bps?: number | null;
  on_time_of?: string | null;
  /** What they brought this shop in the last 30 days. */
  with_you?: WithYou | null;
  /** The job this shop has open with them. */
  job?: { id: string; title: string; state: string; respond_by: string | null } | null;
}

/** Whether `ecomsbd.com/@handle` opens for people. Only the API's own word closes it (QA-11). */
export const hasPublicPage = (profile: { public_page?: boolean } | null | undefined): boolean => profile?.public_page !== false;

export function fromPage(page: CreatorPage): CreatorModel {
  const channel = page.profile ?? page.channel;
  const packages = channel?.rate_card?.packages ?? [];
  const prices: Record<string, number> = {};
  for (const pack of packages) {
    if (pack.terms.model !== 'FLAT') continue;
    const paisa = paisaOf(pack.terms, 'price_paisa');
    prices[pack.format] = Math.min(paisa, prices[pack.format] ?? paisa);
  }
  const stat = mainStat(channel?.stats);
  return {
    handle: page.handle,
    tenantId: null,
    name: page.display_name,
    photo: page.avatar_urls[0] ?? null,
    level: page.level,
    niches: page.niches,
    districts: channel?.about?.districts ?? [],
    platform: stat?.platform ?? null,
    followers: stat?.followers ?? null,
    views: stat?.median_views ?? null,
    engagementBps: stat?.engagement_bps ?? null,
    verified: (channel?.stats ?? []).some((s) => proven(s.source)),
    prices,
    fromPaisa: channel?.rate_from_paisa ?? null,
    hireOpen: Boolean(page.hire_open ?? page.channel),
    band: page.delivered_band,
    arriveBps: page.arrive_bps ?? null,
    onTimeBps: page.on_time_bps ?? channel?.hire_record?.on_time_bps ?? null,
    rating: page.rating_avg ?? null,
    reviews: page.reviews ?? 0,
    review: null,
  };
}

// ------------------------------------------------------------------ shop profile ---

export interface ShopDeal {
  id: string;
  slug: string;
  title_en: string;
  title_bn: string | null;
  category?: string;
  image_url?: string | null;
  display_price_paisa?: number;
  /** What a creator gets per delivered order; `null` until the deal is public. */
  per_delivered_paisa?: number | null;
  commission?: Record<string, unknown> | null;
  deal_mode?: string;
}

/** `GET /network/brands/{id}`, and `GET /network/my-shop` for the shop itself. */
export interface ShopPage {
  id: string;
  name: string;
  category: string | null;
  initial: string;
  active_deals: number;
  active_campaigns: number;
  delivered_band: string | null;
  pays_on_time: boolean;
  /** The month the shop joined, "2026-09". */
  since?: string;
  badges?: string[];
  /** The last statements, oldest first: `true` paid in time. `null` under five of them. */
  payment_strip?: boolean[] | null;
  rating: string | null;
  rating_avg?: string | null;
  reviews?: number;
  following: boolean;
  about_en?: string | null;
  about_bn?: string | null;
  shop_category?: string | null;
  city?: string | null;
  facebook_page?: string | null;
  website?: string | null;
  logo_url?: string | null;
  cover_url?: string | null;
  deals?: ShopDeal[];
  campaigns?: { id: string; title: string; category: string | null }[];
}

/** The deal beside the shop's page: the one that pays most per delivered parcel. */
export function bestDeal(deals: ShopDeal[] | undefined): ShopDeal | null {
  return [...(deals ?? [])].sort((a, b) => (b.per_delivered_paisa ?? 0) - (a.per_delivered_paisa ?? 0))[0] ?? null;
}

/** The word under a channel: who checked its numbers, and when (D2). */
export function sourceKey(stat: Pick<ChannelStat, 'source' | 'read_at'>): 'mv.p.src.checked' | 'mv.p.src.checkedPlain' | 'mv.p.src.support' | 'mv.p.src.told' {
  if (stat.source === 'SUPPORT') return 'mv.p.src.support';
  if (!proven(stat.source)) return 'mv.p.src.told';
  return stat.read_at ? 'mv.p.src.checked' : 'mv.p.src.checkedPlain';
}
