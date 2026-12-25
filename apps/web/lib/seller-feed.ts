/**
 * Matching feeds (ANALYTICS_PROMPT M1–M8) on the web: the seller's Creators feed and the
 * creator feed's new card kinds. Types, the event sink, the EN/BN strings and the pure
 * helpers that word the API's reason codes. Every reason comes from a real feature the
 * API sent; nothing here makes one up.
 */

import type { EventSink } from './discovery';
import { codeText } from './words.ts';

export const SELLER_SURFACES = ['for_you', 'following', 'new', 'saved'] as const;
export type SellerSurface = (typeof SELLER_SURFACES)[number];

/** M5: seller card impressions/opens go to the seller events endpoint, about a creator. */
export const SELLER_CARD_EVENTS: EventSink = { path: '/discovery/seller/events', subject: 'creator_tenant_id' };

export const SELLER_HIDE_REASONS = ['NOT_MY_PRODUCT', 'TOO_SMALL', 'FAR_FROM_MY_BUYERS', 'ALREADY_WORK_WITH'] as const;
export type SellerHideReason = (typeof SELLER_HIDE_REASONS)[number];

export type CardKind = 'BEST_MATCH' | 'POST_SOLD' | 'LOOKALIKE' | 'NEW' | 'FOLLOWING' | 'BENCHMARK';

export interface Reason {
  code: string;
  params: Record<string, unknown>;
}

export interface CreatorCardView {
  creator_tenant_id: string;
  handle: string;
  name: string;
  avatar_url: string | null;
  level: number;
  niches: string[];
  audience_districts: string[];
  channels: { platform: string; followers: number; verified: boolean }[];
}

export interface SellerFeedItem {
  kind: CardKind;
  position: number;
  creator?: CreatorCardView;
  invite_listing_id?: string | null;
  params: Record<string, unknown>;
  chips?: string[];
  why?: Reason[];
  explore?: boolean;
  saved?: boolean;
  following?: boolean;
}

export interface Completeness {
  done: number;
  total: number;
  missing: string[];
}

export interface SellerFeedPage {
  request_id: string;
  model_version: string;
  surface: string;
  event_surface: string;
  items: SellerFeedItem[];
  next_cursor: string | null;
  cached: boolean;
  has_listing: boolean;
  completeness?: Completeness;
  followers?: number;
}

export type SellerAction = 'invite' | 'message' | 'save' | 'unsave' | 'follow' | 'unfollow' | 'hide' | 'unhide';

export function feedPath(surface: SellerSurface | 'home', cursor?: string | null): string {
  const q = new URLSearchParams({ surface });
  if (cursor) q.set('cursor', cursor);
  return `/discovery/seller/feed?${q.toString()}`;
}

/** `?tab=` of `/creators/explore`: the feed tabs, Search all and Shortlists. The old
 * Recommended tab folds into For you (M1). */
export type CreatorsTab = SellerSurface | 'search' | 'shortlists';
export function creatorsTab(value: string | null | undefined): CreatorsTab {
  if (value === 'search' || value === 'shortlists') return value;
  if ((SELLER_SURFACES as readonly string[]).includes(String(value))) return value as SellerSurface;
  return 'for_you';
}

type T = (key: string, vars?: Record<string, string | number>) => string;

function list(values: unknown): string {
  return Array.isArray(values) ? values.map(String).join(', ') : String(values ?? '');
}

/** M4: one reason in plain words, from its code and real params. */
export function reasonText(reason: Reason, t: T, locale = 'en'): string {
  const p = reason.params ?? {};
  switch (reason.code) {
    case 'POST_SOLD':
      return t('sf.why.POST_SOLD', { delivered: Number(p.delivered ?? 0), days: Number(p.days ?? 7), platform: t(`an.pf.${String(p.platform ?? 'OTHER')}`) });
    case 'NICHE_MATCH':
      return t('sf.why.NICHE_MATCH', { category: codeText(String(p.category ?? ''), locale) });
    case 'MATCH':
      return t('sf.why.MATCH', { pct: Number(p.pct ?? 0) });
    case 'DISTRICTS':
      return t('sf.why.DISTRICTS', { districts: list(p.districts) });
    case 'DELIVERED_TOP':
      return t('sf.why.DELIVERED_TOP', { pct: Number(p.top_pct ?? 0) });
    case 'LIKE':
      return t('sf.why.LIKE', { name: String(p.name ?? '') });
    case 'YOU_FOLLOW':
    case 'FOLLOWS_YOU':
    case 'NEW':
      return t(`sf.why.${reason.code}`);
    default:
      return '';
  }
}

/** The card's headline line by kind (real params only). */
export function kindLine(item: SellerFeedItem, t: T): string {
  const p = item.params ?? {};
  switch (item.kind) {
    case 'POST_SOLD':
      return t('sf.kind.POST_SOLD', { delivered: Number(p.delivered ?? 0), days: Number(p.days ?? 7) });
    case 'LOOKALIKE':
      return t('sf.kind.LOOKALIKE', { name: String(p.like ?? '') });
    case 'FOLLOWING':
      return t('sf.kind.FOLLOWING', { posts: Number(p.posts ?? 0), deals: Number(p.deals ?? 0) });
    case 'NEW':
      return t('sf.kind.NEW');
    default:
      return t('sf.kind.BEST_MATCH');
  }
}

export function followersLabel(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, '')}K`;
  return String(n);
}

/** M8: where each missing field is filled in. */
export const SHOP_FIELD_HREF = '/creators/shop-profile';
export const CREATOR_FIELD_HREF = '/studio/profile';

export const sellerFeedEn = {
  'sf.tab.for_you': 'For you',
  'sf.tab.following': 'Following',
  'sf.tab.new': 'New creators',
  'sf.tab.saved': 'Saved',
  'sf.tab.search': 'Search all',
  'sf.title': 'Creators for your shop',
  'sf.subtitle': 'Matched to what you sell. Every card says why.',
  'sf.kind.BEST_MATCH': 'Best match for your deals',
  'sf.kind.POST_SOLD': 'A post that sold: {delivered} delivered in {days} days',
  'sf.kind.LOOKALIKE': 'Like your best creator, {name}',
  'sf.kind.FOLLOWING': 'You follow them: {posts} new posts, {deals} new deals',
  'sf.kind.NEW': 'New on ecomsbd',
  'sf.why.POST_SOLD': 'Their {platform} post had {delivered} delivered orders within {days} days',
  'sf.why.NICHE_MATCH': 'Sells {category}, like you',
  'sf.why.MATCH': '{pct}% match with your listing',
  'sf.why.DISTRICTS': 'Their audience lives where your buyers do: {districts}',
  'sf.why.DELIVERED_TOP': 'Delivery rate in the top {pct}% of creators',
  'sf.why.LIKE': 'Similar to {name}, who sells for you',
  'sf.why.YOU_FOLLOW': 'You follow them',
  'sf.why.FOLLOWS_YOU': 'They follow your shop',
  'sf.why.NEW': 'Joined in the last two weeks',
  'sf.whyThis': 'Why this?',
  'sf.level': 'Level {n}',
  'sf.followers': '{n} {n|follower|followers}',
  'sf.inviteTo': 'Invite to {listing}',
  'sf.invite': 'Invite',
  'sf.invited': 'Invited',
  'sf.postListing': 'Post a listing to invite',
  'sf.message': 'Message',
  'sf.save': 'Save',
  'sf.saved': 'Saved',
  'sf.follow': 'Follow',
  'sf.following': 'Following',
  'sf.hide': 'Not interested',
  'sf.hideTitle': 'Why not this creator?',
  'sf.hide.NOT_MY_PRODUCT': "Doesn't fit my product",
  'sf.hide.TOO_SMALL': 'Audience too small',
  'sf.hide.FAR_FROM_MY_BUYERS': 'Far from my buyers',
  'sf.hide.ALREADY_WORK_WITH': 'I already work with them',
  'sf.hidden': 'Hidden for 90 days.',
  'sf.undo': 'Undo',
  'sf.cancel': 'Cancel',
  'sf.explore': 'New, getting a fair look',
  'sf.bench': 'In {category}, creators get {low} – {high} per delivered order',
  'sf.benchHint': 'From {n} shops. No shop is named.',
  'sf.more': 'Load more',
  'sf.empty.for_you': 'No matches yet. Post a listing and fill in your shop profile to get better matches.',
  'sf.empty.following': 'Follow creators from their cards to see their new posts and deals here.',
  'sf.empty.new': 'No new creators in the last two weeks.',
  'sf.empty.saved': 'Save creators from their cards to keep them here.',
  'sf.followYou': '{n} creators follow your shop',
  'sf.followYouOne': '1 creator follows your shop',
  'sf.better': 'Matches get better when your profile is complete: {done} of {total}',
  'sf.betterCreator': 'Matches get better when your profile is complete: {done} of {total}',
  'sf.field.logo': 'logo',
  'sf.field.cover': 'cover photo',
  'sf.field.about': 'about',
  'sf.field.category': 'category',
  'sf.field.links': 'page or website',
  'sf.field.city': 'city',
  'sf.field.photo': 'photo',
  'sf.field.bio': 'bio',
  'sf.field.niches': 'niches',
  'sf.field.districts': 'audience districts',
  'sf.field.channel': 'a channel link',
  'sf.field.posts': '2 posts added to deals',
  'sf.fill': 'Fill in',
  'sf.homeTitle': 'Creators matched to your shop',
  'sf.homeStudio': 'Deals matched to you',
  'sf.seeAll': 'See all',
  'sf.rail.how': 'How matching works',
  'sf.rail.howBody': 'We match on what you sell, where your buyers live and how creators deliver. Invites, saves and "Not interested" teach it what you want.',
  'cf.tab.paid_work': 'Paid work',
  'cf.newFromFollowed': 'New from a shop you follow',
  'cf.shops': 'Shops you may like',
  'cf.shopDeals': '{n} live deals',
  'cf.paidTitle': 'Paid work',
  'cf.paidEarly': 'Early access',
  'cf.paidEarlyBody': 'Brands will soon pay creators for posts. Tell us you want it and we will tell you first.',
  'cf.paidWant': 'I want paid work',
  'cf.paidThanks': 'Noted. We will tell you first.',
  'cf.paidOpen': 'Open briefs that fit you',
  'cf.hidden': 'Hidden for 90 days.',
  'cf.followers': '{n} {n|shop follows|shops follow} you',
  'cf.followersOne': '1 shop follows you',
} as const;

export type SellerFeedKey = keyof typeof sellerFeedEn;

export const sellerFeedBn: Record<SellerFeedKey, string> = {
  'sf.tab.for_you': 'আপনার জন্য',
  'sf.tab.following': 'ফলো করছেন',
  'sf.tab.new': 'নতুন ক্রিয়েটর',
  'sf.tab.saved': 'সেভ করা',
  'sf.tab.search': 'সব খুঁজুন',
  'sf.title': 'আপনার শপের জন্য ক্রিয়েটর',
  'sf.subtitle': 'আপনি যা বিক্রি করেন তার সাথে মিলিয়ে। প্রতিটি কার্ড কারণ বলে।',
  'sf.kind.BEST_MATCH': 'আপনার ডিলের জন্য সেরা মিল',
  'sf.kind.POST_SOLD': 'একটি পোস্ট বিক্রি এনেছে: {days} দিনে {delivered}টি ডেলিভারি',
  'sf.kind.LOOKALIKE': 'আপনার সেরা ক্রিয়েটর {name}-এর মতো',
  'sf.kind.FOLLOWING': 'আপনি ফলো করেন: {posts}টি নতুন পোস্ট, {deals}টি নতুন ডিল',
  'sf.kind.NEW': 'ecomsbd-এ নতুন',
  'sf.why.POST_SOLD': 'তাঁর {platform} পোস্টে {days} দিনে {delivered}টি অর্ডার ডেলিভারি হয়েছে',
  'sf.why.NICHE_MATCH': 'আপনার মতো {category} বিক্রি করেন',
  'sf.why.MATCH': 'আপনার লিস্টিংয়ের সাথে {pct}% মিল',
  'sf.why.DISTRICTS': 'তাঁর অডিয়েন্স আপনার ক্রেতাদের এলাকায়: {districts}',
  'sf.why.DELIVERED_TOP': 'ডেলিভারি হার সেরা {pct}% ক্রিয়েটরের মধ্যে',
  'sf.why.LIKE': 'আপনার হয়ে বিক্রি করা {name}-এর মতো',
  'sf.why.YOU_FOLLOW': 'আপনি তাঁকে ফলো করেন',
  'sf.why.FOLLOWS_YOU': 'তিনি আপনার শপ ফলো করেন',
  'sf.why.NEW': 'গত দুই সপ্তাহে যোগ দিয়েছেন',
  'sf.whyThis': 'কেন এটি?',
  'sf.level': 'লেভেল {n}',
  'sf.followers': '{n} ফলোয়ার',
  'sf.inviteTo': '{listing}-এ আমন্ত্রণ',
  'sf.invite': 'আমন্ত্রণ',
  'sf.invited': 'আমন্ত্রিত',
  'sf.postListing': 'আমন্ত্রণ জানাতে একটি লিস্টিং দিন',
  'sf.message': 'মেসেজ',
  'sf.save': 'সেভ',
  'sf.saved': 'সেভ করা',
  'sf.follow': 'ফলো',
  'sf.following': 'ফলো করছেন',
  'sf.hide': 'আগ্রহ নেই',
  'sf.hideTitle': 'কেন এই ক্রিয়েটর নয়?',
  'sf.hide.NOT_MY_PRODUCT': 'আমার পণ্যের সাথে মেলে না',
  'sf.hide.TOO_SMALL': 'অডিয়েন্স খুব ছোট',
  'sf.hide.FAR_FROM_MY_BUYERS': 'আমার ক্রেতাদের থেকে দূরে',
  'sf.hide.ALREADY_WORK_WITH': 'আগে থেকেই একসাথে কাজ করি',
  'sf.hidden': '৯০ দিনের জন্য লুকানো হয়েছে।',
  'sf.undo': 'ফিরিয়ে আনুন',
  'sf.cancel': 'বাতিল',
  'sf.explore': 'নতুন, ন্যায্য সুযোগ পাচ্ছেন',
  'sf.bench': '{category}-এ ক্রিয়েটররা প্রতি ডেলিভারি অর্ডারে পান {low} – {high}',
  'sf.benchHint': '{n}টি শপ থেকে। কোনো শপের নাম নেই।',
  'sf.more': 'আরও দেখুন',
  'sf.empty.for_you': 'এখনো মিল নেই। একটি লিস্টিং দিন ও শপ প্রোফাইল পূরণ করুন, আরও ভালো মিল পাবেন।',
  'sf.empty.following': 'কার্ড থেকে ক্রিয়েটর ফলো করুন, তাঁদের নতুন পোস্ট ও ডিল এখানে আসবে।',
  'sf.empty.new': 'গত দুই সপ্তাহে নতুন ক্রিয়েটর নেই।',
  'sf.empty.saved': 'কার্ড থেকে ক্রিয়েটর সেভ করুন, এখানে থাকবে।',
  'sf.followYou': '{n} জন ক্রিয়েটর আপনার শপ ফলো করেন',
  'sf.followYouOne': '১ জন ক্রিয়েটর আপনার শপ ফলো করেন',
  'sf.better': 'প্রোফাইল পূর্ণ হলে মিল আরও ভালো হয়: {total}টির মধ্যে {done}টি',
  'sf.betterCreator': 'প্রোফাইল পূর্ণ হলে মিল আরও ভালো হয়: {total}টির মধ্যে {done}টি',
  'sf.field.logo': 'লোগো',
  'sf.field.cover': 'কভার ছবি',
  'sf.field.about': 'পরিচিতি',
  'sf.field.category': 'ক্যাটাগরি',
  'sf.field.links': 'পেজ বা ওয়েবসাইট',
  'sf.field.city': 'শহর',
  'sf.field.photo': 'ছবি',
  'sf.field.bio': 'পরিচিতি',
  'sf.field.niches': 'নিশ',
  'sf.field.districts': 'অডিয়েন্সের জেলা',
  'sf.field.channel': 'একটি চ্যানেল লিংক',
  'sf.field.posts': 'ডিলে যোগ করা ২টি পোস্ট',
  'sf.fill': 'পূরণ করুন',
  'sf.homeTitle': 'আপনার শপের সাথে মেলে এমন ক্রিয়েটর',
  'sf.homeStudio': 'আপনার সাথে মেলে এমন ডিল',
  'sf.seeAll': 'সব দেখুন',
  'sf.rail.how': 'মিল যেভাবে হয়',
  'sf.rail.howBody': 'আপনি কী বিক্রি করেন, ক্রেতারা কোথায় থাকেন আর ক্রিয়েটররা কেমন ডেলিভারি দেন, তা মিলিয়ে দেখি। আমন্ত্রণ, সেভ আর "আগ্রহ নেই" থেকে এটি শেখে।',
  'cf.tab.paid_work': 'পেইড কাজ',
  'cf.newFromFollowed': 'আপনার ফলো করা শপের নতুন ডিল',
  'cf.shops': 'আপনার পছন্দ হতে পারে এমন শপ',
  'cf.shopDeals': '{n}টি চালু ডিল',
  'cf.paidTitle': 'পেইড কাজ',
  'cf.paidEarly': 'আগাম সুযোগ',
  'cf.paidEarlyBody': 'শিগগিরই ব্র্যান্ডগুলো পোস্টের জন্য ক্রিয়েটরদের টাকা দেবে। আগ্রহ জানান, আমরা আগে আপনাকে জানাব।',
  'cf.paidWant': 'আমি পেইড কাজ চাই',
  'cf.paidThanks': 'জানানো হলো। আমরা আগে আপনাকে জানাব।',
  'cf.paidOpen': 'আপনার সাথে মেলে এমন খোলা ব্রিফ',
  'cf.hidden': '৯০ দিনের জন্য লুকানো হয়েছে।',
  'cf.followers': '{n}টি শপ আপনাকে ফলো করে',
  'cf.followersOne': '১টি শপ আপনাকে ফলো করে',
};
