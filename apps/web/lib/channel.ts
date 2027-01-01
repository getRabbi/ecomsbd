import { money, number, type NetLocale } from './network.ts';

/**
 * The V6 channel profile on `ecomsbd.com/@handle` (spec §3.1, WP-H1.3): types,
 * copy and pure helpers. Every number is shown with its source; a number the
 * platform did not report is never shown as verified.
 */

export type SourceLevel = 'L0' | 'L1' | 'L2' | 'SUPPORT';

export interface ChannelStat {
  platform: string;
  title: string | null;
  handle: string | null;
  url: string;
  followers: number | null;
  source: SourceLevel;
  median_views: number | null;
  engagement_bps: number | null;
  read_at: string | null;
}

export interface ChannelVideo {
  platform: string;
  content_id: string;
  kind: string;
  url: string;
  title: string | null;
  published_at: string | null;
  views: number | null;
  source: SourceLevel;
  featured: boolean;
  sponsored: boolean;
}

export type HireTerms = { model: string; settle_days?: number } & Record<string, unknown>;

export interface RatePackage {
  id: string;
  format: string;
  platform: string | null;
  title: string | null;
  terms: HireTerms;
  delivery_days: number;
  revisions: number;
  extras: { rush_days?: number; rush_paisa?: number };
}

export interface ChannelProfile {
  stats: ChannelStat[];
  videos: ChannelVideo[];
  video_count: number;
  rate_card: { note_en: string | null; note_bn: string | null; packages: RatePackage[] } | null;
  rate_from_paisa: number | null;
  /** H4: earned badges (`backend/app/creator_profiles/growth.py`). */
  badges?: string[];
  availability: { status: 'OPEN' | 'BUSY' | 'CLOSED'; until: string | null } | null;
  about: {
    headline_en: string | null;
    headline_bn: string | null;
    brands: string[];
    style_tags: string[];
    districts: string[];
    languages: string[];
  } | null;
  media_kit: boolean;
  /** WP "Two personas": what only signed-in shops see (`rate_card`, `availability`). */
  signed_in_only?: readonly string[];
  /** H6: finished hires, on time, reviews of hires; each part only from 5 (`backend/app/hires/reviews.py`). */
  hire_record?: HireRecord | null;
}

export interface HireRecord {
  finished_band?: string;
  on_time_bps?: number;
  rating?: string;
  rating_avg?: string;
  reviews?: number;
  tags?: string[];
  recent?: { stars: number; tags: string[]; month: string }[];
}

export const CHANNEL_TABS = ['home', 'videos', 'rates', 'reviews', 'shop', 'about'] as const;
export type ChannelTab = (typeof CHANNEL_TABS)[number];

/** `?tab=`: anything unknown is Home. */
export function channelTab(raw: string | undefined): ChannelTab {
  return (CHANNEL_TABS as readonly string[]).includes(raw ?? '') ? (raw as ChannelTab) : 'home';
}

export const PLATFORM_NAMES: Record<string, string> = {
  youtube: 'YouTube',
  facebook: 'Facebook',
  facebook_page: 'Facebook Page',
  facebook_profile: 'Facebook',
  facebook_group: 'Facebook Group',
  instagram: 'Instagram',
  tiktok: 'TikTok',
  whatsapp: 'WhatsApp',
  whatsapp_channel: 'WhatsApp Channel',
};

export function platformName(code: string | null): string {
  return code ? (PLATFORM_NAMES[code] ?? code) : '';
}

const FORMAT_NAMES: Record<string, [string, string]> = {
  MIDROLL_SEGMENT: ['Product segment inside a video', 'ভিডিওর ভেতরে প্রোডাক্ট সেগমেন্ট'],
  DEDICATED_VIDEO: ['Dedicated video', 'পুরো ভিডিও প্রোডাক্ট নিয়ে'],
  SHORT_VIDEO: ['Reel / Short / TikTok', 'রিল / শর্টস / টিকটক'],
  OVERLAY_LOWER_THIRD: ['Lower-third overlay', 'নিচের দিকে ওভারলে বার'],
  OVERLAY_CORNER: ['Corner badge', 'কোণায় ব্যাজ'],
  OVERLAY_TOP_BANNER: ['Top banner', 'ওপরের ব্যানার'],
  END_CARD: ['End card', 'শেষে প্রোডাক্ট স্লেট'],
  PINNED_LINK: ['Pinned link and code', 'পিন করা লিংক ও কোড'],
  STORY_SET: ['Story set', 'স্টোরি সেট'],
  LIVE_SHOUTOUT: ['Live shout-out', 'লাইভে প্রোডাক্টের কথা'],
  LIVE_SELLING: ['Live selling session', 'লাইভ সেলিং সেশন'],
  UGC_ASSET: ['Ad-ready video or photos (UGC)', 'বিজ্ঞাপনের জন্য ভিডিও/ছবি (UGC)'],
  GIVEAWAY: ['Giveaway', 'গিভঅ্যাওয়ে'],
  BUNDLE: ['Bundle', 'বান্ডেল'],
};

export const FORMAT_CODES = Object.keys(FORMAT_NAMES);

export function formatName(code: string, locale: NetLocale): string {
  const names = FORMAT_NAMES[code];
  return names ? names[locale === 'bn' ? 1 : 0] : code;
}

/** What the server calls a job without a name of its own (`hires/formats.yaml`), where that differs from ours. */
const WRITTEN: Record<string, string> = {
  'Lower-third overlay bar': 'OVERLAY_LOWER_THIRD',
  'Corner badge or logo': 'OVERLAY_CORNER',
  'Top banner strip': 'OVERLAY_TOP_BANNER',
  'Story set (3–5 frames)': 'STORY_SET',
  'Shout-out in a live': 'LIVE_SHOUTOUT',
  'Bundle (several formats in one hire)': 'BUNDLE',
};

/** A job's title: its own name as it was written, or its format's name in the reader's language. */
export function jobTitle(title: string, locale: string): string {
  const code = WRITTEN[title] ?? FORMAT_CODES.find((one) => formatName(one, 'en') === title);
  return code ? formatName(code, locale === 'bn' ? 'bn' : 'en') : title;
}

const words = {
  en: {
    home: 'Home', videos: 'Videos', rates: 'Rate card', reviews: 'Reviews', shop: 'Shop', about: 'About',
    hires: '{n} finished hires', onTime: '{n} on time', rating: '★ {rating} · {n} reviews of paid work',
    noReviews: 'Reviews show here once 5 sellers have written one.', mostSaid: 'Sellers often say',
    L0: 'Creator-reported', L1: 'Verified ✓', L2: 'Verified ✓', SUPPORT: 'Checked by ecomsbd',
    followers: 'followers', median: 'median views (last 10)', engagement: 'engagement',
    open: 'Open for work', busy: 'Busy until {date}', closed: 'Not taking work',
    hire: 'Hire', hirePackage: 'Hire now', mediaKit: 'Media kit', print: 'Print or save as PDF',
    from: 'from {price}', days: '{n} days', revisions: '{n} revisions', rush: 'Rush ({n} days): +{price}',
    noVideos: 'No videos yet.', noRates: 'No public packages. Send a custom offer.', views: 'views',
    signInRates: 'Packages and availability show to signed-in shops.',
    sponsored: 'Sponsored work', brands: 'Brands worked with', styles: 'Style', districts: 'Audience districts',
    languages: 'Languages', featured: 'Featured work', generated: 'Numbers read from the platforms by ecomsbd on {date}.',
    flat: '{price}', cpm: '{rate} per 1,000 verified views, up to {cap}',
    flatCpm: '{base} + {rate} per 1,000 views, up to {cap}', cpc: '{rate} per click, up to {cap}',
    cpa: 'Commission on delivered orders', plusCpa: '{base} + commission on delivered orders',
    VERIFIED_VIEWS: 'Verified views', TOP_RATED: 'Top rated', ON_TIME_PRO: 'On-time pro', RISING: 'Rising',
    LIVE_SELLER: 'Live seller',
  },
  bn: {
    home: 'হোম', videos: 'ভিডিও', rates: 'রেট কার্ড', reviews: 'রিভিউ', shop: 'শপ', about: 'পরিচিতি',
    hires: '{n}টি হায়ার শেষ', onTime: '{n} সময়মতো', rating: '★ {rating} · পেইড কাজের {n}টি রিভিউ',
    noReviews: '৫ জন সেলার রিভিউ দিলে এখানে দেখা যাবে।', mostSaid: 'সেলাররা প্রায়ই বলেন',
    L0: 'ক্রিয়েটরের দেওয়া তথ্য', L1: 'যাচাই করা ✓', L2: 'যাচাই করা ✓', SUPPORT: 'ecomsbd যাচাই করেছে',
    followers: 'ফলোয়ার', median: 'মাঝামাঝি ভিউ (শেষ ১০)', engagement: 'এনগেজমেন্ট',
    open: 'কাজ নিচ্ছেন', busy: '{date} পর্যন্ত ব্যস্ত', closed: 'এখন কাজ নিচ্ছেন না',
    hire: 'হায়ার করুন', hirePackage: 'এখনই হায়ার করুন', mediaKit: 'মিডিয়া কিট', print: 'প্রিন্ট বা PDF সেভ করুন',
    from: '{price} থেকে', days: '{n} দিন', revisions: '{n} বার সংশোধন', rush: 'জরুরি ({n} দিন): +{price}',
    noVideos: 'এখনো কোনো ভিডিও নেই।', noRates: 'পাবলিক প্যাকেজ নেই। নিজের অফার পাঠান।', views: 'ভিউ',
    signInRates: 'প্যাকেজ আর কবে ফ্রি আছেন, তা সাইন-ইন করা শপ দেখতে পায়।',
    sponsored: 'স্পনসর করা কাজ', brands: 'যেসব ব্র্যান্ডের সাথে কাজ করেছেন', styles: 'স্টাইল', districts: 'দর্শকের জেলা',
    languages: 'ভাষা', featured: 'বাছাই করা কাজ', generated: '{date} তারিখে ecomsbd প্ল্যাটফর্ম থেকে সংখ্যাগুলো নিয়েছে।',
    flat: '{price}', cpm: 'প্রতি ১,০০০ যাচাই করা ভিউ {rate}, সর্বোচ্চ {cap}',
    flatCpm: '{base} + প্রতি ১,০০০ ভিউ {rate}, সর্বোচ্চ {cap}', cpc: 'প্রতি ক্লিক {rate}, সর্বোচ্চ {cap}',
    cpa: 'ডেলিভারি হওয়া অর্ডারে কমিশন', plusCpa: '{base} + ডেলিভারি হওয়া অর্ডারে কমিশন',
    VERIFIED_VIEWS: 'যাচাই করা ভিউ', TOP_RATED: 'সেরা রেটিং', ON_TIME_PRO: 'সময়মতো কাজ', RISING: 'উঠতি',
    LIVE_SELLER: 'লাইভ বিক্রেতা',
  },
} as const;

export type ChannelWord = keyof (typeof words)['en'];
export const channelWords = words;

export function word(key: ChannelWord, locale: NetLocale, values: Record<string, string> = {}): string {
  return words[locale][key].replace(/\{(\w+)\}/g, (_m: string, name: string) => values[name] ?? '');
}

export function count(value: number, locale: NetLocale): string {
  return new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD').format(value);
}

function amount(terms: HireTerms, key: string): number {
  const value = terms[key];
  return typeof value === 'number' ? value : 0;
}

/** One line for any pricing model (spec §2.3). */
export function termsLine(terms: HireTerms, locale: NetLocale): string {
  const m = (key: string) => money(amount(terms, key), locale);
  switch (terms.model) {
    case 'FLAT':
      return word('flat', locale, { price: m('price_paisa') });
    case 'CPM':
      return word('cpm', locale, { rate: m('rate_per_1000_paisa'), cap: m('cap_paisa') });
    case 'FLAT_PLUS_CPM':
      return word('flatCpm', locale, { base: m('base_paisa'), rate: m('rate_per_1000_paisa'), cap: m('cap_paisa') });
    case 'CPC':
      return word('cpc', locale, { rate: m('rate_per_click_paisa'), cap: m('cap_paisa') });
    case 'CPA':
      return word('cpa', locale);
    case 'HYBRID':
      return word('plusCpa', locale, { base: termsLine(terms.base as HireTerms, locale) });
    default:
      return terms.model;
  }
}

export function percent(bps: number, locale: NetLocale): string {
  const text = (bps / 100).toFixed(1).replace(/\.0$/, '');
  return `${locale === 'bn' ? text.replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)] ?? d) : text}%`;
}

export function dateLine(iso: string, locale: NetLocale): string {
  return new Intl.DateTimeFormat(locale === 'bn' ? 'bn-BD' : 'en-GB', {
    day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Dhaka',
  }).format(new Date(iso));
}

export function availabilityLine(a: ChannelProfile['availability'], locale: NetLocale, now = new Date()): string | null {
  if (!a) return null;
  if (a.status === 'CLOSED') return word('closed', locale);
  if (a.status === 'BUSY' && a.until && new Date(a.until) > now) {
    return word('busy', locale, { date: dateLine(a.until, locale) });
  }
  return word('open', locale);
}

/** A privacy-safe embed for a video; `null` = show a link card (no embed for it). */
export function embedUrl(video: Pick<ChannelVideo, 'platform' | 'content_id' | 'url'>): string | null {
  if (video.platform === 'youtube' && /^[A-Za-z0-9_-]{11}$/.test(video.content_id)) {
    return `https://www.youtube-nocookie.com/embed/${video.content_id}`;
  }
  if (video.platform === 'tiktok' && /^\d{8,25}$/.test(video.content_id)) {
    return `https://www.tiktok.com/player/v1/${video.content_id}?rel=0`;
  }
  if (video.platform === 'facebook_page' && video.url.startsWith('https://www.facebook.com/')) {
    return `https://www.facebook.com/plugins/video.php?href=${encodeURIComponent(video.url)}&show_text=false`;
  }
  return null;
}

/** schema.org `ProfilePage`; only API-verified follower counts are stated. */
export function profileJsonLd(
  store: { display_name: string; handle: string; bio_en: string | null },
  channel: ChannelProfile,
  site: string,
): Record<string, unknown> {
  return {
    '@context': 'https://schema.org',
    '@type': 'ProfilePage',
    mainEntity: {
      '@type': 'Person',
      name: store.display_name,
      alternateName: `@${store.handle}`,
      url: `${site}/@${store.handle}`,
      description: store.bio_en ?? undefined,
      sameAs: channel.stats.map((s) => s.url),
      interactionStatistic: channel.stats
        .filter((s) => (s.source === 'L1' || s.source === 'L2') && s.followers !== null)
        .map((s) => ({
          '@type': 'InteractionCounter',
          interactionType: 'https://schema.org/FollowAction',
          userInteractionCount: s.followers,
          interactionService: { '@type': 'WebSite', name: platformName(s.platform) },
        })),
    },
  };
}

export { money, number };
