import type { ChannelProfile, ChannelStat, RatePackage } from './channel';
import type { ReviewLine } from './market-v2';
import { readWhole } from './numbers.ts';

/** V6 WP-H1.4: seller Explore, shortlists and compare (spec §3.2). Mirrors `/v1/creators/explore`. */

export interface ExploreCard {
  handle: string;
  display_name: string;
  avatar_urls: string[];
  niches: string[];
  level: number;
  rating: string | null;
  rating_avg?: string | null;
  reviews?: number;
  delivered_band: string | null;
  stats: ChannelStat[];
  rate_from_paisa: number | null;
  availability: NonNullable<ChannelProfile['availability']>;
  /** H4: earned badges (`creator_profiles/growth.py`). */
  badges?: string[];
  reasons: string[];
  /** Marketplace V2 (absent from an older API): the lowest flat price of each format. */
  prices?: Record<string, number>;
  hire_open?: boolean;
  /** Where their audience lives. */
  districts?: string[];
  on_time_bps?: number | null;
  /** Of how many jobs, as a band. */
  on_time_of?: string | null;
  /** The share of delivered orders, and of how many. `null`: too few to say (D10). */
  arrive_bps?: number | null;
  arrive_of?: string | null;
  /** What the creator brought this shop in the last 30 days (`working=true` only). */
  with_you?: WithYou | null;
  /** On a creator saved from a match (`/shortlists` `saved`). */
  creator_tenant_id?: string;
  /** The newest review with words, without its author's name. */
  review?: ReviewLine | null;
}

/** One creator and one shop, the last 30 days (`market/together.py`). */
export interface WithYou {
  days: number;
  orders: number;
  delivered: number;
  returned: number;
  finished: number;
  sales_paisa: number;
  commission_paisa: number;
}

export interface ExplorePage {
  items: ExploreCard[];
  total: number;
  next_offset: number | null;
  advanced_filters: boolean;
  /** The lowest flat price of each format over everyone found, not over this page. */
  format_prices?: Record<string, number>;
  /** Over all creators, whatever is filtered: the prices of the goals and the niches of the chips. */
  all_prices?: Record<string, number>;
  all_niches?: string[];
  /** How many creators work with this shop now. */
  working?: number;
}

export interface CompareCard extends ExploreCard {
  packages: RatePackage[];
  median_views?: number | null;
  /** By format: the price, what this shop pays with its fee, and that per 1,000 usual views. */
  deals?: Record<string, { price_paisa: number; total_paisa: number; per_1000_views_paisa: number | null }>;
}

export interface Shortlist {
  id: string;
  name: string;
  items: { id: string; note: string | null; creator: ExploreCard | null }[];
}

export const EXPLORE_SORTS = ['recommended', 'best_value', 'most_views', 'top_rated', 'new', 'lowest_price', 'most_delivered'] as const;
export const EXPLORE_REASONS = ['NICHE_MATCH', 'VERIFIED_CHANNEL', 'TOP_RATED', 'OPEN_FOR_WORK'] as const;
/** Filters of the advanced set . */
export const ADVANCED_FIELDS = ['min_followers', 'min_median_views', 'max_price', 'format'] as const;
export const MAX_COMPARE = 4;

export interface ExploreFilters {
  q: string;
  platform: string;
  niche: string;
  verified: boolean;
  available: boolean;
  min_followers: string;
  min_median_views: string;
  /** Taka in the form, paisa in the query. */
  max_price: string;
  format: string;
  sort: string;
}

export const NO_FILTERS: ExploreFilters = {
  q: '', platform: '', niche: '', verified: false, available: false, min_followers: '', min_median_views: '',
  max_price: '', format: '', sort: 'recommended',
};

/** D9: whether the seller set any filter (the sort is not a filter): only then "Clear filters". */
export function hasFilters(filters: ExploreFilters): boolean {
  return (Object.keys(NO_FILTERS) as (keyof ExploreFilters)[]).some(
    (key) => key !== 'sort' && filters[key] !== NO_FILTERS[key],
  );
}

/** The filters typed as a number, and the largest value each can ask for. */
export const NUMBER_FILTERS = { min_followers: 9_999_999_999, min_median_views: 9_999_999_999, max_price: 99_999_999 } as const;
export type NumberFilter = keyof typeof NUMBER_FILTERS;

/** "2200", "2,200", "২২০০" or "২,২০০" as 2200; `null` when blank or not a whole number (QA-05). */
function numberFilter(filters: ExploreFilters, key: NumberFilter): number | null {
  const value = readWhole(filters[key]);
  return value !== null && value <= NUMBER_FILTERS[key] ? value : null;
}

/** The number filters that hold something no number can be read from. A blank one is no filter. */
export function wrongNumbers(filters: ExploreFilters): NumberFilter[] {
  return (Object.keys(NUMBER_FILTERS) as NumberFilter[]).filter((key) => filters[key].trim() !== '' && numberFilter(filters, key) === null);
}

/** The query for `/creators/explore`; blank and invalid values are left out. "Lowest price" is about one format. */
export function exploreQuery(filters: ExploreFilters, offset = 0, priceFormat = ''): string {
  const query = new URLSearchParams();
  for (const key of ['q', 'platform', 'niche', 'format'] as const) {
    const value = filters[key].trim();
    if (value) query.set(key, value);
  }
  if (filters.verified) query.set('verified', 'true');
  if (filters.available) query.set('available', 'true');
  for (const key of ['min_followers', 'min_median_views'] as const) {
    const value = numberFilter(filters, key);
    if (value !== null) query.set(key, String(value));
  }
  const taka = numberFilter(filters, 'max_price');
  if (taka !== null) query.set('max_price_paisa', String(taka * 100));
  query.set('sort', filters.sort);
  if (priceFormat && filters.sort === 'lowest_price') query.set('price_format', priceFormat);
  if (offset) query.set('offset', String(offset));
  return query.toString();
}

export type ShortlistItem = Shortlist['items'][number];

/** Every shortlist this creator stands in, with the row that says so (QA-10). */
export function memberships(lists: Shortlist[], handle: string): { list: Shortlist; item: ShortlistItem }[] {
  return lists.flatMap((list) => list.items.filter((item) => item.creator?.handle === handle).map((item) => ({ list, item })));
}

/** Tick or untick a creator for the comparison; one more than `max` is not added. */
export function toggleCompare<C extends { handle: string }>(chosen: C[], creator: C, max: number = MAX_COMPARE): C[] {
  if (chosen.some((c) => c.handle === creator.handle)) return chosen.filter((c) => c.handle !== creator.handle);
  return chosen.length >= max ? chosen : [...chosen, creator];
}

/** The stat a card leads with: proven channels first, then the most typical views. */
export function leadStat(stats: ChannelStat[]): ChannelStat | null {
  const rank = (s: ChannelStat) => (s.source === 'L1' || s.source === 'L2' ? 1 : 0);
  return (
    [...stats].sort(
      (a, b) => rank(b) - rank(a) || (b.median_views ?? -1) - (a.median_views ?? -1) || (b.followers ?? 0) - (a.followers ?? 0),
    )[0] ?? null
  );
}

export const exploreEn = {
  'hire.ex.title': 'Explore creators',
  'hire.ex.subtitle': 'Compare verified views and prices, then hire directly.',
  'hire.ex.link': 'Explore creators to hire',
  'hire.ex.search': 'Name, handle or style',
  'hire.ex.any': 'Any',
  'hire.ex.niche': 'Niche',
  'hire.ex.sort': 'Sort',
  'hire.ex.sort.recommended': 'Recommended for your products',
  'hire.ex.sort.best_value': 'Most views per ৳',
  'hire.ex.sort.most_views': 'Most views',
  'hire.ex.sort.top_rated': 'Top rated',
  'hire.ex.sort.new': 'New',
  'hire.ex.sort.lowest_price': 'Lowest price',
  'hire.ex.sort.most_delivered': 'Most delivered',
  'hire.ex.verified': 'Verified channel only',
  'hire.ex.available': 'Open for work now',
  'hire.ex.minFollowers': 'Followers at least',
  'hire.ex.minViews': 'Typical views at least',
  'hire.ex.maxPrice': 'Price at most (৳)',
  'hire.ex.maxPriceHint': "The creator's own price, before ecomsbd's fee.",
  'hire.ex.wrongNumber': 'Write a whole number, like 2200 or 2,200.',
  'hire.ex.empty': 'No creator matches these filters.',
  'hire.ex.found': '{n} {n|creator|creators}',
  'hire.ex.more': 'Next page',
  'hire.ex.first': 'First page',
  'hire.ex.profile': 'Open profile',
  'hire.ex.save': 'Save',
  'hire.ex.saved': 'Saved',
  'hire.ex.compare': 'Compare',
  'hire.ex.comparing': 'Compare side by side',
  'hire.ex.close': 'Close',
  'hire.ex.lists': 'Shortlists',
  'hire.ex.newList': 'New shortlist',
  'hire.ex.create': 'Create',
  'hire.ex.delete': 'Delete list',
  'hire.ex.remove': 'Remove',
  'hire.ex.gone': 'This creator is no longer listed.',
  'hire.ex.saveTo': 'Save to',
  'hire.ex.price': 'Price from',
  'hire.ex.views': 'Typical views',
  'hire.ex.followers': 'Followers',
  'hire.ex.rating': 'Rating',
  'hire.ex.packages': 'Packages',
  'hire.ex.reason.NICHE_MATCH': 'Matches your products',
  'hire.ex.reason.VERIFIED_CHANNEL': 'Verified channel',
  'hire.ex.reason.TOP_RATED': 'Top rated',
  'hire.ex.reason.OPEN_FOR_WORK': 'Open for work',
};

export const exploreBn: typeof exploreEn = {
  'hire.ex.title': 'ক্রিয়েটর খুঁজুন',
  'hire.ex.subtitle': 'যাচাই করা ভিউ ও দাম মিলিয়ে দেখুন, তারপর সরাসরি হায়ার করুন।',
  'hire.ex.link': 'হায়ার করার জন্য ক্রিয়েটর খুঁজুন',
  'hire.ex.search': 'নাম, হ্যান্ডেল বা স্টাইল',
  'hire.ex.any': 'সব',
  'hire.ex.niche': 'বিষয়',
  'hire.ex.sort': 'সাজান',
  'hire.ex.sort.recommended': 'আপনার প্রোডাক্টের জন্য মানানসই',
  'hire.ex.sort.best_value': 'প্রতি টাকায় বেশি ভিউ',
  'hire.ex.sort.most_views': 'বেশি ভিউ',
  'hire.ex.sort.top_rated': 'সেরা রেটিং',
  'hire.ex.sort.new': 'নতুন',
  'hire.ex.sort.lowest_price': 'কম দাম আগে',
  'hire.ex.sort.most_delivered': 'বেশি ডেলিভারি',
  'hire.ex.verified': 'শুধু যাচাই করা চ্যানেল',
  'hire.ex.available': 'এখন কাজ নিচ্ছেন',
  'hire.ex.minFollowers': 'কমপক্ষে ফলোয়ার',
  'hire.ex.minViews': 'কমপক্ষে সাধারণ ভিউ',
  'hire.ex.maxPrice': 'সর্বোচ্চ দাম (৳)',
  'hire.ex.maxPriceHint': 'ক্রিয়েটরের নিজের দাম, ecomsbd-এর ফি ছাড়া।',
  'hire.ex.wrongNumber': 'পূর্ণ সংখ্যা লিখুন, যেমন ২২০০ বা ২,২০০।',
  'hire.ex.empty': 'এই ফিল্টারে কোনো ক্রিয়েটর মেলেনি।',
  'hire.ex.found': '{n} জন ক্রিয়েটর',
  'hire.ex.more': 'পরের পাতা',
  'hire.ex.first': 'প্রথম পাতা',
  'hire.ex.profile': 'প্রোফাইল দেখুন',
  'hire.ex.save': 'সেভ করুন',
  'hire.ex.saved': 'সেভ হয়েছে',
  'hire.ex.compare': 'তুলনা করুন',
  'hire.ex.comparing': 'পাশাপাশি তুলনা',
  'hire.ex.close': 'বন্ধ করুন',
  'hire.ex.lists': 'শর্টলিস্ট',
  'hire.ex.newList': 'নতুন শর্টলিস্ট',
  'hire.ex.create': 'তৈরি করুন',
  'hire.ex.delete': 'লিস্ট মুছুন',
  'hire.ex.remove': 'সরান',
  'hire.ex.gone': 'এই ক্রিয়েটর এখন আর তালিকায় নেই।',
  'hire.ex.saveTo': 'যেখানে সেভ হবে',
  'hire.ex.price': 'শুরুর দাম',
  'hire.ex.views': 'সাধারণ ভিউ',
  'hire.ex.followers': 'ফলোয়ার',
  'hire.ex.rating': 'রেটিং',
  'hire.ex.packages': 'প্যাকেজ',
  'hire.ex.reason.NICHE_MATCH': 'আপনার প্রোডাক্টের সাথে মেলে',
  'hire.ex.reason.VERIFIED_CHANNEL': 'যাচাই করা চ্যানেল',
  'hire.ex.reason.TOP_RATED': 'সেরা রেটিং',
  'hire.ex.reason.OPEN_FOR_WORK': 'কাজ নিচ্ছেন',
};
