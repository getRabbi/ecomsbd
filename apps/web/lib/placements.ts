import { formatName } from './channel.ts';

/**
 * Fees program P1: where a seller's ad appears. Every format of
 * `backend/app/hires/formats.yaml` maps to one drawn scene (`PlacementFrame`),
 * with its platforms, position options and time on screen, and one line of copy
 * written for the seller: what their buyer sees. The phone app has the same
 * scenes and words (`lib/l10n/placement_strings.dart`).
 */

export type PlacementLocale = 'en' | 'bn';

export const SCENES = [
  'midroll', 'dedicated', 'short', 'lowerThird', 'corner', 'topBanner', 'endCard',
  'pinned', 'story', 'live', 'ugc', 'giveaway', 'bundle',
] as const;
export type PlacementScene = (typeof SCENES)[number];

export const POSITIONS = ['FIRST_THIRD', 'MIDDLE', 'END'] as const;
export type PlacementPosition = (typeof POSITIONS)[number];

export interface Placement {
  scene: PlacementScene;
  platforms: readonly string[];
  positions: readonly PlacementPosition[];
  /** Seconds on screen: at least the first, at most the second; `null` when the format sets none. */
  seconds: readonly [number, number | null] | null;
  /** Share of the video's viewers who see it (`EXPOSURE` in `discovery/hire/predict.py`); `null`: nothing to count. */
  exposure: number | null;
}

const OVERLAY_PLATFORMS = ['youtube', 'facebook_page', 'instagram', 'tiktok', 'facebook_profile'] as const;

export const PLACEMENTS: Record<string, Placement> = {
  MIDROLL_SEGMENT: { scene: 'midroll', platforms: ['youtube', 'facebook_page'], positions: POSITIONS, seconds: [20, 90], exposure: 0.6 },
  DEDICATED_VIDEO: { scene: 'dedicated', platforms: ['youtube', 'facebook_page', 'tiktok'], positions: [], seconds: null, exposure: 1 },
  SHORT_VIDEO: { scene: 'short', platforms: ['instagram', 'facebook_page', 'youtube', 'tiktok'], positions: [], seconds: [15, 90], exposure: 1 },
  OVERLAY_LOWER_THIRD: { scene: 'lowerThird', platforms: OVERLAY_PLATFORMS, positions: [], seconds: [10, null], exposure: 0.6 },
  OVERLAY_CORNER: { scene: 'corner', platforms: OVERLAY_PLATFORMS, positions: [], seconds: [30, null], exposure: 0.7 },
  OVERLAY_TOP_BANNER: { scene: 'topBanner', platforms: OVERLAY_PLATFORMS, positions: [], seconds: [10, null], exposure: 0.6 },
  END_CARD: { scene: 'endCard', platforms: OVERLAY_PLATFORMS, positions: [], seconds: [5, 10], exposure: 0.3 },
  PINNED_LINK: { scene: 'pinned', platforms: ['youtube', 'facebook_page', 'instagram'], positions: [], seconds: null, exposure: 0.2 },
  STORY_SET: { scene: 'story', platforms: ['facebook_page', 'instagram'], positions: [], seconds: null, exposure: 1 },
  LIVE_SHOUTOUT: { scene: 'live', platforms: ['facebook_page', 'youtube', 'tiktok'], positions: [], seconds: [120, null], exposure: 1 },
  LIVE_SELLING: { scene: 'live', platforms: ['facebook_page'], positions: [], seconds: null, exposure: 1 },
  UGC_ASSET: { scene: 'ugc', platforms: [], positions: [], seconds: null, exposure: null },
  GIVEAWAY: { scene: 'giveaway', platforms: ['facebook_page', 'instagram', 'youtube'], positions: [], seconds: null, exposure: 1 },
  BUNDLE: { scene: 'bundle', platforms: OVERLAY_PLATFORMS, positions: [], seconds: null, exposure: 1 },
};

export const PLACEMENT_FORMATS = Object.keys(PLACEMENTS);

export interface FrameCopy {
  title: string;
  channel: string;
  code: string;
  sponsored: string;
  offer: string;
  segment: string;
  order: string;
  caption: string;
  shop: string;
  pinned: string;
  live: string;
  ask: string;
  answer: string;
  win: string;
  video: string;
  reel: string;
  story: string;
}

export interface PlacementCopy {
  title: string;
  lead: string;
  tabs: string;
  position: string;
  anyPosition: string;
  noFormat: string;
  sponsorFormat: string;
  secondsRange: string;
  secondsMin: string;
  anywhere: string;
  line: string;
  positions: Record<PlacementPosition, string>;
  scenes: Record<PlacementScene, { name: string; body: string }>;
  frame: FrameCopy;
}

export const placementCopy: Record<PlacementLocale, PlacementCopy> = {
  en: {
    title: 'Where your ad appears',
    lead: 'Pick a format to see what your buyer sees.',
    tabs: 'Ad formats',
    position: 'Where in the video',
    anyPosition: 'The creator decides',
    noFormat: 'Not decided yet',
    sponsorFormat: 'Ad format',
    secondsRange: '{min}–{max} seconds on screen',
    secondsMin: 'At least {min} seconds on screen',
    anywhere: 'You post it yourself, anywhere',
    line: 'Ad placement',
    positions: { FIRST_THIRD: 'First third', MIDDLE: 'Middle', END: 'Near the end' },
    scenes: {
      midroll: { name: 'Mid-roll segment', body: 'The creator stops to show your product and talk about it, inside the video.' },
      dedicated: { name: 'Dedicated video', body: 'The whole video is about your product, from start to end.' },
      short: { name: 'Short / Reel', body: 'A full-screen vertical video of your product, with your code and link in the caption.' },
      lowerThird: { name: 'Lower-third bar', body: 'Your name, offer and code run along the bottom while buyers watch.' },
      corner: { name: 'Corner badge', body: 'Your logo and QR stay in the corner while the video plays.' },
      topBanner: { name: 'Top banner', body: 'Your offer runs in a slim line across the top.' },
      endCard: { name: 'End card', body: 'The video ends on your product, its price and the order link.' },
      pinned: { name: 'Pinned link', body: 'Your link and code stay first in the comments, where buyers look for them.' },
      story: { name: 'Story set', body: 'Three to five story frames about your product, with your link to tap.' },
      live: { name: 'In a live', body: 'The creator shows your product live and answers buyers as they ask.' },
      ugc: { name: 'Ready-made ad (UGC)', body: 'You get the video or photos and run them as your own ad.' },
      giveaway: { name: 'Giveaway', body: 'Buyers join to win your product and get to know your shop.' },
      bundle: { name: 'Bundle', body: 'Buyers meet your product more than once: a video, a reel and a story.' },
    },
    frame: {
      title: 'Five Eid looks on one budget',
      channel: '@creator',
      code: 'CREATOR10',
      sponsored: 'Sponsored',
      offer: '10% off · code CREATOR10',
      segment: 'Sponsored segment',
      order: 'Order now',
      caption: 'Where to get the three-piece? Code CREATOR10 — link below',
      shop: 'Your shop',
      pinned: 'Pinned by @creator',
      live: 'LIVE',
      ask: 'What is the price?',
      answer: 'Any other colours?',
      win: 'Win this three-piece',
      video: 'Video',
      reel: 'Reel',
      story: 'Story',
    },
  },
  bn: {
    title: 'আপনার বিজ্ঞাপন কোথায় দেখা যাবে',
    lead: 'একটা ফরম্যাট বেছে দেখুন, ক্রেতা কী দেখবেন।',
    tabs: 'বিজ্ঞাপনের ফরম্যাট',
    position: 'ভিডিওর কোন জায়গায়',
    anyPosition: 'ক্রিয়েটর ঠিক করবেন',
    noFormat: 'এখনো ঠিক হয়নি',
    sponsorFormat: 'বিজ্ঞাপনের ফরম্যাট',
    secondsRange: 'স্ক্রিনে {min}–{max} সেকেন্ড',
    secondsMin: 'স্ক্রিনে কমপক্ষে {min} সেকেন্ড',
    anywhere: 'আপনি নিজে যেখানে খুশি চালাবেন',
    line: 'বিজ্ঞাপনের জায়গা',
    positions: { FIRST_THIRD: 'শুরুর দিকে', MIDDLE: 'মাঝখানে', END: 'শেষের দিকে' },
    scenes: {
      midroll: { name: 'মিড-রোল সেগমেন্ট', body: 'ভিডিওর ভেতরেই ক্রিয়েটর থেমে আপনার পণ্য দেখান আর কথা বলেন।' },
      dedicated: { name: 'পুরো ভিডিও', body: 'শুরু থেকে শেষ পর্যন্ত পুরো ভিডিওটাই আপনার পণ্য নিয়ে।' },
      short: { name: 'শর্ট / রিল', body: 'পুরো স্ক্রিনে আপনার পণ্যের খাড়া ভিডিও, ক্যাপশনে কোড আর লিংক।' },
      lowerThird: { name: 'লোয়ার-থার্ড বার', body: 'ক্রেতা দেখার সময় নিচে আপনার নাম, অফার আর কোড ভাসে।' },
      corner: { name: 'কর্নার ব্যাজ', body: 'ভিডিও চলার সময় কোণে আপনার লোগো আর QR থাকে।' },
      topBanner: { name: 'টপ ব্যানার', body: 'ওপরে সরু একটা লাইনে আপনার অফার দেখা যায়।' },
      endCard: { name: 'এন্ড কার্ড', body: 'ভিডিও শেষ হয় আপনার পণ্য, দাম আর অর্ডারের লিংক দিয়ে।' },
      pinned: { name: 'পিন করা লিংক', body: 'কমেন্টের সবার ওপরে আপনার লিংক আর কোড, ক্রেতা যেখানে খোঁজেন।' },
      story: { name: 'স্টোরি সেট', body: 'আপনার পণ্য নিয়ে তিন থেকে পাঁচটা স্টোরি, সাথে চাপ দেওয়ার লিংক।' },
      live: { name: 'লাইভে', body: 'ক্রিয়েটর লাইভে আপনার পণ্য দেখান আর ক্রেতার প্রশ্নের উত্তর দেন।' },
      ugc: { name: 'তৈরি বিজ্ঞাপন (UGC)', body: 'ভিডিও বা ছবি আপনি পান, নিজের বিজ্ঞাপন হিসেবে চালান।' },
      giveaway: { name: 'গিভঅ্যাওয়ে', body: 'আপনার পণ্য জিততে ক্রেতারা অংশ নেন, আর আপনার শপ চেনেন।' },
      bundle: { name: 'বান্ডেল', body: 'ক্রেতা আপনার পণ্য একাধিকবার দেখেন: ভিডিও, রিল আর স্টোরিতে।' },
    },
    frame: {
      title: 'এক বাজেটে পাঁচটা ঈদ লুক',
      channel: '@creator',
      code: 'CREATOR10',
      sponsored: 'স্পনসরড',
      offer: '১০% ছাড় · কোড CREATOR10',
      segment: 'স্পনসরড অংশ',
      order: 'অর্ডার করুন',
      caption: 'থ্রি-পিসটা কোথায় পাবেন? কোড CREATOR10 — লিংক নিচে',
      shop: 'আপনার শপ',
      pinned: '@creator পিন করেছেন',
      live: 'লাইভ',
      ask: 'দাম কত?',
      answer: 'আর কোন রং আছে?',
      win: 'থ্রি-পিসটা জিতে নিন',
      video: 'ভিডিও',
      reel: 'রিল',
      story: 'স্টোরি',
    },
  },
};

/** "20–90 seconds on screen", or `null` when the format sets no time. */
export function secondsLine(format: string, locale: PlacementLocale): string | null {
  const seconds = PLACEMENTS[format]?.seconds;
  if (!seconds) return null;
  const c = placementCopy[locale];
  const n = (value: number) => value.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-US');
  return seconds[1] === null
    ? c.secondsMin.replace('{min}', n(seconds[0]))
    : c.secondsRange.replace('{min}', n(seconds[0])).replace('{max}', n(seconds[1]));
}

/** Per cent of the video's viewers who see the format; `null` when all of them do, or nobody can count. */
export function exposureShare(format: string): number | null {
  const share = PLACEMENTS[format]?.exposure;
  return typeof share === 'number' && share < 1 ? Math.round(share * 100) : null;
}

export interface AgreedPlacement {
  format: string;
  position: PlacementPosition | null;
}

/**
 * The agreed format and position as one readable line of the brief: "Ad placement:
 * Product segment inside a video · Middle". The API has no field for it, so this
 * line is the agreement both sides read, and `readPlacement` draws it back.
 */
export function placementLine(format: string, position: string | null, locale: PlacementLocale): string | null {
  const entry = PLACEMENTS[format];
  if (!entry) return null;
  const c = placementCopy[locale];
  const spot = entry.positions.find((p) => p === position);
  return `${c.line}: ${formatName(format, locale)}${spot ? ` · ${c.positions[spot]}` : ''}`;
}

/** The agreed placement in a brief (either language), or `null` when no line names one. */
export function readPlacement(texts: readonly unknown[]): AgreedPlacement | null {
  const locales = ['en', 'bn'] as const;
  for (const text of texts) {
    if (typeof text !== 'string') continue;
    for (const raw of text.split('\n')) {
      const line = raw.trim();
      for (const locale of locales) {
        const prefix = `${placementCopy[locale].line}: `;
        if (!line.startsWith(prefix)) continue;
        const [name, spot] = line.slice(prefix.length).split(' · ');
        const format = PLACEMENT_FORMATS.find((code) => formatName(code, locale) === name);
        if (!format) continue;
        const position = PLACEMENTS[format]?.positions.find((p) => placementCopy[locale].positions[p] === spot) ?? null;
        return { format, position };
      }
    }
  }
  return null;
}

/** A hire's placement: its own format, and the position its brief agreed. */
export function hirePlacement(format: string, brief: Record<string, unknown> | null | undefined): AgreedPlacement | null {
  if (!PLACEMENTS[format]) return null;
  const messages = Array.isArray(brief?.key_messages) ? brief.key_messages : [];
  const agreed = readPlacement([...messages, brief?.instructions]);
  return { format, position: agreed?.format === format ? agreed.position : null };
}

/** The offer's brief with its placement line first, so the creator reads it before anything else. */
export function withPlacement(brief: string, format: string, position: string | null, locale: PlacementLocale): string {
  const line = placementLine(format, position, locale);
  return line ? `${line}\n${brief.trim()}` : brief.trim();
}
