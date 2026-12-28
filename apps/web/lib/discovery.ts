/**
 * V5 Phase M5 in the workstation: the discovery engine's feeds, search, hide
 * reasons, saves, follows and the seller's recommended creators (mirrors
 * `backend/app/api/v1/discovery.py`).
 *
 * Pure helpers and copy only; the hooks and components live next to the
 * Studio feed. Impressions are the one signal the client must produce itself:
 * a card counts once per feed response when at least half of it stays visible
 * for a second (§4.3), and events go to the API in batches (every 15 s, 20
 * events, or when the page is hidden).
 */

export type FeedSurface = 'for_you' | 'trending' | 'new' | 'following';
export const FEED_SURFACES: readonly FeedSurface[] = ['for_you', 'trending', 'new', 'following'];

export const HIDE_REASONS = ['NOT_MY_NICHE', 'COMMISSION_LOW', 'SELLER_TRUST', 'ALREADY_PROMOTED'] as const;
export type HideReason = (typeof HIDE_REASONS)[number];

export interface ReasonChip {
  code: string;
  en: string;
  bn: string;
}

export interface DiscoveryItem {
  id: string;
  slug: string;
  title_en: string;
  title_bn: string | null;
  category: string;
  display_price_paisa: number;
  per_delivered_paisa: number;
  image_urls: string[];
  video_seconds?: number | null;
  seller_name: string;
  seller_slug: string | null;
  badges: string[];
  deal_mode: string;
  /** Q-1 (a72001): when the deal's shop first published any deal (L10 "New shops"). */
  shop_first_published_at?: string | null;
  position: number;
  source: string;
  reason_chips: ReasonChip[];
  explore: boolean;
  saved: boolean;
  /** Marketplace V2: the shop, when its profile is open to creators. */
  shop?: { id: string; city: string | null; category: string | null; rating_avg?: string | null; reviews?: number } | null;
}

export interface DiscoveryPage {
  request_id: string;
  model_version: string;
  surface: string;
  items: DiscoveryItem[];
  next_cursor: string | null;
  cached: boolean;
}

export interface Preferences {
  muted_categories: string[];
  digest_off: boolean;
}

export interface FollowView {
  id: string;
  seller_name: string;
  seller_slug: string | null;
  created_at: string;
}

export interface RecommendedCreator {
  handle: string;
  name: string;
  level: number;
  niches: string[];
  audience_districts: string[];
  reason_chips: ReasonChip[];
  invite_capped: boolean;
}

export interface InviteTopResult {
  sent: number;
  remaining_today: number;
  items: { handle: string; ok: boolean; code?: string; invite_id?: string }[];
}

// ------------------------------------------------------------ impressions ---

/** §4.3: a card is seen when ≥ 50% of it stays visible for ≥ 1 s. */
export const VISIBLE_RATIO = 0.5;
export const VISIBLE_MS = 1000;
export const BATCH_SIZE = 20;
export const FLUSH_MS = 15_000;

export type ClientEventType = 'impression' | 'open' | 'dwell' | 'share_click' | 'copy_link' | 'search';

export interface ClientEvent {
  type: ClientEventType;
  id: string;
  listing_id?: string;
  /** V6 (`lib/hire-signals.ts`): a campaign or a creator instead of a deal. */
  campaign_id?: string;
  creator_handle?: string;
  /** M5: a seller's creator card. */
  creator_tenant_id?: string;
  /** M2: a shop or paid-work card in the creator feed (default: a deal). */
  item_kind?: 'listing' | 'new_from_followed' | 'shop' | 'paid_work';
  entity_id?: string;
  surface?: string;
  request_id?: string;
  position?: number;
  platform?: 'web';
  dwell_bucket?: string;
  query_hash?: string;
}

/** Where events go and what they are about. */
export interface EventSink {
  path: string;
  subject: 'listing_id' | 'campaign_id' | 'creator_handle' | 'creator_tenant_id';
}

export const DEAL_EVENTS: EventSink = { path: '/discovery/events', subject: 'listing_id' };

/** Where a card was served: carried to the deal page and back on take / apply. */
export interface FeedPosition {
  surface: string;
  request_id: string;
  position: number;
}

/** A per-tab unique client event id: the API drops repeats of the same id. */
export function eventId(random: () => number = Math.random, now: () => number = Date.now): string {
  return `${now().toString(36)}-${Math.floor(random() * 1e9).toString(36)}`;
}

/**
 * Seen-once bookkeeping for one feed response. `seen(listing)` is `true`
 * the first time a listing qualifies; later qualifications are ignored, so a
 * card scrolled past twice is one impression.
 */
export class ImpressionLedger {
  private readonly counted = new Set<string>();

  seen(requestId: string, listingId: string): boolean {
    const key = `${requestId}:${listingId}`;
    if (this.counted.has(key)) return false;
    this.counted.add(key);
    return true;
  }
}

/**
 * The outgoing batch: `add` returns the events to send once 20 are waiting;
 * `drain` empties it (the 15-second timer and `pagehide`).
 */
export class EventBatch {
  private queue: ClientEvent[] = [];

  add(event: ClientEvent): ClientEvent[] | null {
    this.queue.push(event);
    if (this.queue.length >= BATCH_SIZE) return this.drain();
    return null;
  }

  drain(): ClientEvent[] {
    const out = this.queue;
    this.queue = [];
    return out;
  }

  get size(): number {
    return this.queue.length;
  }
}

/** Dwell on a deal page, in the buckets the API accepts. */
export function dwellBucket(ms: number): string {
  const s = ms / 1000;
  if (s < 2) return '0-2';
  if (s < 5) return '2-5';
  if (s < 15) return '5-15';
  if (s < 60) return '15-60';
  return '60+';
}

/**
 * A search is counted by a hash of its text, never the text itself (FNV-1a,
 * 32-bit, hex): enough to group repeats, useless for reading what was typed.
 */
export function queryHash(query: string): string {
  let hash = 0x811c9dc5;
  for (const char of query.trim().toLowerCase()) {
    hash ^= char.codePointAt(0) ?? 0;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, '0');
}

/** The deal page link from a feed card, carrying where it was served. */
export function dealHref(slug: string, where: FeedPosition | null): string {
  const base = `/studio/deals/${encodeURIComponent(slug)}`;
  if (!where) return base;
  const params = new URLSearchParams({ s: where.surface, rid: where.request_id, pos: String(where.position) });
  return `${base}?${params.toString()}`;
}

/** The same page with its confirm step open: what is agreed is read before anything is taken. */
export function takeHref(slug: string, where: FeedPosition | null): string {
  const href = dealHref(slug, where);
  return `${href}${href.includes('?') ? '&' : '?'}take=1`;
}

/** Reads `dealHref`'s parameters back; anything malformed is dropped. */
export function feedPositionFrom(params: { get(name: string): string | null }): FeedPosition | null {
  const surface = params.get('s');
  const requestId = params.get('rid');
  const position = Number(params.get('pos'));
  if (!surface || !requestId || !Number.isInteger(position) || position < 1 || position > 500) return null;
  if (!/^[a-z_]{1,16}$/.test(surface) || requestId.length > 40) return null;
  return { surface, request_id: requestId, position };
}

export function chipText(chip: ReasonChip, locale: 'en' | 'bn'): string {
  return (locale === 'bn' ? chip.bn : chip.en) || chip.en;
}

// ------------------------------------------------------------------ copy ---

export const discoveryEn = {
  'disc.tab.for_you': 'For you',
  'disc.tab.trending': 'Trending',
  'disc.tab.new': 'New',
  'disc.tab.following': 'Following',
  'disc.search': 'Search deals',
  'disc.searchHint': 'Panjabi, saree, skincare… English, Bangla or Banglish',
  'disc.searchClear': 'Clear',
  'disc.empty.for_you': 'No deals for you yet. Complete your niches and audience to get better matches.',
  'disc.empty.trending': 'Nothing is trending right now.',
  'disc.empty.new': 'No new deals in the last days.',
  'disc.empty.following': 'Follow sellers from a deal page to see their new deals here.',
  'disc.empty.search': 'No deals match that search.',
  'disc.save': 'Save',
  'disc.saved': 'Saved',
  'disc.savedTitle': 'Saved deals',
  'disc.hide': 'Not for me',
  'disc.hideTitle': 'Why is this not for you?',
  'disc.hide.NOT_MY_NICHE': 'Not my niche',
  'disc.hide.COMMISSION_LOW': 'Commission too low',
  'disc.hide.SELLER_TRUST': "I don't trust this seller",
  'disc.hide.ALREADY_PROMOTED': 'I already promote this',
  'disc.hidden': 'Hidden. You will see fewer deals like it.',
  'disc.undoHide': 'Close',
  'disc.similar': 'Similar deals',
  'disc.follow': 'Follow seller',
  'disc.following': 'Following',
  'disc.unfollow': 'Unfollow',
  'disc.followsTitle': 'Sellers you follow',
  'disc.prefs': 'Feed settings',
  'disc.prefsMuted': 'Hide these categories from my feeds',
  'disc.prefsDigest': 'Morning digest (10:00): top new deals for me',
  'disc.prefsSave': 'Save settings',
  'disc.prefsSaved': 'Settings saved',
  'disc.explore': 'New to try',
  'disc.seller.discover': 'Discover creators',
  'disc.seller.discoverHint': 'Creators most likely to sell this deal, best first.',
  'disc.seller.pickDeal': 'Deal',
  'disc.seller.none': 'No matching creators yet. Try again when more creators join.',
  'disc.seller.inviteTop': 'Invite top {count}',
  'disc.seller.inviteOne': 'Invite',
  'disc.seller.capped': 'Has many open invites today',
  'disc.seller.sent': '{count} {count|invite|invites} sent · {left} left today',
  'disc.seller.level': 'Level {level}',
  'disc.seller.lookalike': 'Creators like your best creator',
  'disc.seller.lookalikeNone': 'Once a creator delivers orders for you, creators like them appear here.',
} as const;

export type DiscoveryKey = keyof typeof discoveryEn;

export const discoveryBn: Record<DiscoveryKey, string> = {
  'disc.tab.for_you': 'আপনার জন্য',
  'disc.tab.trending': 'ট্রেন্ডিং',
  'disc.tab.new': 'নতুন',
  'disc.tab.following': 'ফলো করা',
  'disc.search': 'ডিল খুঁজুন',
  'disc.searchHint': 'পাঞ্জাবি, শাড়ি, স্কিনকেয়ার… ইংরেজি, বাংলা বা বাংলিশ',
  'disc.searchClear': 'মুছুন',
  'disc.empty.for_you': 'এখনো আপনার জন্য ডিল নেই। নিশ ও অডিয়েন্স পূরণ করলে আরও ভালো মিল পাবেন।',
  'disc.empty.trending': 'এই মুহূর্তে কিছু ট্রেন্ডিং নেই।',
  'disc.empty.new': 'গত কয়েক দিনে নতুন ডিল নেই।',
  'disc.empty.following': 'ডিল পেজ থেকে সেলার ফলো করুন, তাদের নতুন ডিল এখানে আসবে।',
  'disc.empty.search': 'এই সার্চে কোনো ডিল মেলেনি।',
  'disc.save': 'সেভ',
  'disc.saved': 'সেভ করা',
  'disc.savedTitle': 'সেভ করা ডিল',
  'disc.hide': 'আমার জন্য নয়',
  'disc.hideTitle': 'কেন এটি আপনার জন্য নয়?',
  'disc.hide.NOT_MY_NICHE': 'আমার নিশ নয়',
  'disc.hide.COMMISSION_LOW': 'কমিশন কম',
  'disc.hide.SELLER_TRUST': 'এই সেলারকে ভরসা করি না',
  'disc.hide.ALREADY_PROMOTED': 'আগেই প্রচার করছি',
  'disc.hidden': 'লুকানো হয়েছে। এমন ডিল কম দেখবেন।',
  'disc.undoHide': 'বন্ধ করুন',
  'disc.similar': 'এমন আরও ডিল',
  'disc.follow': 'সেলার ফলো করুন',
  'disc.following': 'ফলো করছেন',
  'disc.unfollow': 'আনফলো',
  'disc.followsTitle': 'যাদের ফলো করছেন',
  'disc.prefs': 'ফিড সেটিংস',
  'disc.prefsMuted': 'এই ক্যাটাগরিগুলো আমার ফিডে দেখাবেন না',
  'disc.prefsDigest': 'সকালের ডাইজেস্ট (১০টা): আমার জন্য সেরা নতুন ডিল',
  'disc.prefsSave': 'সেটিংস সেভ করুন',
  'disc.prefsSaved': 'সেটিংস সেভ হয়েছে',
  'disc.explore': 'নতুন কিছু',
  'disc.seller.discover': 'ক্রিয়েটর খুঁজুন',
  'disc.seller.discoverHint': 'যারা এই ডিল সবচেয়ে বেশি বিক্রি করতে পারেন, সেরা আগে।',
  'disc.seller.pickDeal': 'ডিল',
  'disc.seller.none': 'এখনো মেলে এমন ক্রিয়েটর নেই। আরও ক্রিয়েটর যোগ দিলে আবার দেখুন।',
  'disc.seller.inviteTop': 'সেরা {count} জনকে আমন্ত্রণ',
  'disc.seller.inviteOne': 'আমন্ত্রণ',
  'disc.seller.capped': 'আজ অনেক আমন্ত্রণ অপেক্ষায় আছে',
  'disc.seller.sent': '{count}টি আমন্ত্রণ পাঠানো হয়েছে · আজ বাকি {left}',
  'disc.seller.level': 'লেভেল {level}',
  'disc.seller.lookalike': 'আপনার সেরা ক্রিয়েটরের মতো ক্রিয়েটর',
  'disc.seller.lookalikeNone': 'কোনো ক্রিয়েটর আপনার অর্ডার ডেলিভার করলে, তার মতো ক্রিয়েটররা এখানে দেখাবে।',
};
