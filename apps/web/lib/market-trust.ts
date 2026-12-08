/**
 * V5 WP-M6.1 in the workstation: double-blind reviews, the creator's level,
 * the seller's badges and the opt-in monthly leaderboard (mirrors
 * `backend/app/api/v1/market_trust.py`).
 *
 * Ratings, levels and badges are the nightly numbers; a review counts from the
 * next night. The leaderboard never shows an amount.
 */

export type Side = 'SELLER' | 'CREATOR';
export type ReviewState = 'NOT_YET' | 'OPEN' | 'CLOSED';
export type Badge = 'PAYS_ON_TIME' | 'HIGH_DELIVERY' | 'FAST_REPLY';

export const BADGES: readonly Badge[] = ['PAYS_ON_TIME', 'HIGH_DELIVERY', 'FAST_REPLY'];

/** Tag codes by the author's side (mirrors `app/reviews/trust.py` TAGS). */
export const REVIEW_TAGS: Record<Side, readonly string[]> = {
  SELLER: [
    'GREAT_CONTENT',
    'ON_BRIEF',
    'POSTED_ON_TIME',
    'REAL_BUYERS',
    'EASY_TO_WORK_WITH',
    'SLOW_TO_POST',
    'OFF_BRIEF',
    'LOW_EFFORT',
  ],
  CREATOR: [
    'PAYS_ON_TIME',
    'GOOD_PRODUCT',
    'FAST_REPLY',
    'CLEAR_TERMS',
    'FAST_SHIPPING',
    'LATE_PAYMENT',
    'SLOW_REPLY',
    'MANY_RETURNS',
  ],
};
export const MAX_TAGS = 5;
export const TEXT_MAX = 500;

export interface ReviewView {
  id: string;
  /** A V5 contract or a V6 hire: exactly one of the two. */
  contract_id: string | null;
  hire_id?: string | null;
  author_side: Side;
  stars: number;
  tags: string[];
  text: string | null;
  text_masked: boolean;
  submitted_at: string;
  revealed: boolean;
  deal?: { title_en?: string | null; title_bn?: string | null };
  counterpart?: { name?: string; handle?: string | null };
}

export interface ContractReview {
  contract_id: string;
  side: Side;
  state: ReviewState;
  opens_at: string | null;
  closes_at: string | null;
  can_write: boolean;
  tags: string[];
  mine: ReviewView | null;
  theirs_submitted: boolean;
  theirs: ReviewView | null;
  enabled?: boolean;
}

export interface PendingReview {
  contract_id: string;
  listing_id: string;
  opens_at: string;
  closes_at: string;
  deal: { title_en?: string | null; title_bn?: string | null };
  counterpart: { name?: string; handle?: string | null };
}

export interface LevelProgress {
  delivered: number;
  failed: number;
  lower_bound: number;
  upheld_disputes: number;
  next: {
    level: number;
    name: string;
    min_delivered: number;
    min_lower_bound: number;
    max_upheld: number | null;
    delivered_to_go: number;
  } | null;
}

export interface CreatorTrust {
  kind: 'CREATOR';
  level: number;
  level_name: string;
  level_changed_at: string | null;
  progress: LevelProgress;
  history: { from: number; to: number; changed_at: string }[];
  rating: string | null;
  reviews: number;
  leaderboard_opt_in: boolean;
  leaderboard: { month: string; rank: number; of: number } | null;
  computed: boolean;
  reviews_enabled: boolean;
}

export interface SellerTrust {
  kind: 'SELLER';
  badges: Badge[];
  progress: {
    PAYS_ON_TIME: { on_time_statements: number; needed: number; within_days: number; overdue_now: boolean; escrow_funded: boolean };
    HIGH_DELIVERY: { parcels: number; needed_parcels: number; lower_bound: number | null; needed_lower_bound: number };
    FAST_REPLY: { threads: number; needed_threads: number; median_minutes: number | null; under_minutes: number };
  };
  delivered_rate_band: string | null;
  rating: string | null;
  reviews: number;
  computed: boolean;
  reviews_enabled: boolean;
}

export interface LeaderboardEntry {
  rank: number;
  handle: string;
  display_name: string;
  level: number;
  orders_band: string | null;
}

export interface Leaderboard {
  month: string;
  entries: LeaderboardEntry[];
  count: number;
  updated_at: string | null;
  opted_in: boolean;
  me: { month: string; rank: number; of: number } | null;
}

/** `★★★★☆` for 4 of 5. */
export function starLine(stars: number): string {
  const n = Math.max(0, Math.min(5, Math.round(stars)));
  return '★'.repeat(n) + '☆'.repeat(5 - n);
}

/** Toggle a tag of `side` (or of an explicit list), keeping at most {@link MAX_TAGS}; unknown tags are ignored. */
export function toggleTag(side: Side | readonly string[], picked: readonly string[], tag: string): string[] {
  const allowed = typeof side === 'string' ? REVIEW_TAGS[side] : side;
  if (!allowed.includes(tag)) return [...picked];
  if (picked.includes(tag)) return picked.filter((t) => t !== tag);
  if (picked.length >= MAX_TAGS) return [...picked];
  return [...picked, tag];
}

/** A review is ready to send with 1-5 stars and text within the limit. */
export function canSubmitReview(stars: number, text: string): boolean {
  return Number.isInteger(stars) && stars >= 1 && stars <= 5 && text.trim().length <= TEXT_MAX;
}

/** 0-100: how far a creator is towards the next level's delivered orders. */
export function levelPercent(progress: Pick<LevelProgress, 'delivered' | 'next'>): number {
  if (!progress.next) return 100;
  if (progress.next.min_delivered <= 0) return 100;
  return Math.max(0, Math.min(100, Math.floor((progress.delivered / progress.next.min_delivered) * 100)));
}

/** Days left (rounded up) before a review window closes; 0 once closed. */
export function daysLeft(closesAt: string | null, now: Date = new Date()): number {
  if (!closesAt) return 0;
  const ms = new Date(closesAt).getTime() - now.getTime();
  return ms <= 0 ? 0 : Math.ceil(ms / 86_400_000);
}

export const trustEn = {
  'nav.studioLevel': 'Level & reviews',
  'trust.studio.title': 'Level & reviews',
  'trust.studio.subtitle': 'Your level grows with delivered orders. Reviews from sellers appear once both sides wrote one, or after 14 days.',
  'trust.seller.title': 'Reviews & badges',
  'trust.seller.subtitle': 'Creators review your deals; badges come from how you pay, deliver and reply.',
  'trust.seller.link': 'Reviews & badges',
  'trust.nightly': 'Updated every night.',
  'trust.notYet': 'Your numbers appear after tonight’s update.',
  'trust.level': 'Level {level}',
  'trust.level.NEW': 'New',
  'trust.level.RISING': 'Rising',
  'trust.level.PRO': 'Pro',
  'trust.level.STAR': 'Star',
  'trust.level.unlocks.1': 'Take OPEN deals.',
  'trust.level.unlocks.2': 'Sellers’ auto-approve rules accept you.',
  'trust.level.unlocks.3': 'Premium deals (Level 3 and up).',
  'trust.level.unlocks.4': 'A featured storefront slot.',
  'trust.level.next': 'Next: Level {level} ({name})',
  'trust.level.toGo': '{count} more delivered orders',
  'trust.level.rate': 'Delivered rate (lower bound) at least {rate}%',
  'trust.level.disputes': 'At most {count} upheld dispute against you',
  'trust.level.top': 'You are at the top level.',
  'trust.level.numbers': 'Delivered {delivered} · Not delivered {failed} · Upheld disputes {upheld}',
  'trust.level.history': 'Level changes',
  'trust.level.change': 'Level {from} → {to}',
  'trust.rating': 'Rating',
  'trust.rating.value': '{rating} from {count} reviews',
  'trust.rating.none': 'No reviews yet',
  'trust.badges': 'Badges',
  'trust.badges.none': 'No badges yet.',
  'trust.badge.PAYS_ON_TIME': 'Pays on time',
  'trust.badge.HIGH_DELIVERY': 'High delivery',
  'trust.badge.FAST_REPLY': 'Fast reply',
  'trust.badge.how.PAYS_ON_TIME': '{done} of {needed} statements paid within {days} days',
  'trust.badge.how.PAYS_ON_TIME.overdue': 'Withheld while a statement is overdue.',
  'trust.badge.how.HIGH_DELIVERY': '{parcels} of {needed} parcels in 180 days',
  'trust.badge.how.FAST_REPLY': '{threads} of {needed} chats; median first reply {minutes}',
  'trust.badge.minutes': '{minutes} min',
  'trust.badge.noReply': '—',
  'trust.deliveredBand': 'Delivered rate: {band}',
  'trust.reviews.pending': 'Waiting for your review',
  'trust.reviews.pendingEmpty': 'Nothing to review. A deal opens for reviews when it ends, or 14 days after its first payment.',
  'trust.reviews.closes': '{days} days left',
  'trust.reviews.write': 'Write review',
  'trust.reviews.received': 'Reviews you received',
  'trust.reviews.receivedEmpty': 'No reviews yet.',
  'trust.reviews.given': 'Reviews you wrote',
  'trust.reviews.givenEmpty': 'You have not written a review yet.',
  'trust.reviews.blind': 'Hidden until both sides review, or the 14 days end.',
  'trust.reviews.masked': 'Contact details were hidden.',
  'trust.reviews.off': 'Reviews are not open yet.',
  'trust.form.stars': 'Stars',
  'trust.form.tags': 'What stood out (up to 5)',
  'trust.form.text': 'A few words (optional)',
  'trust.form.send': 'Send review',
  'trust.form.final': 'A review is final. The other side sees it when both wrote one, or after 14 days.',
  'trust.form.cancel': 'Cancel',
  'trust.tag.GREAT_CONTENT': 'Great content',
  'trust.tag.ON_BRIEF': 'Followed the brief',
  'trust.tag.POSTED_ON_TIME': 'Posted on time',
  'trust.tag.REAL_BUYERS': 'Real buyers',
  'trust.tag.EASY_TO_WORK_WITH': 'Easy to work with',
  'trust.tag.SLOW_TO_POST': 'Slow to post',
  'trust.tag.OFF_BRIEF': 'Off brief',
  'trust.tag.LOW_EFFORT': 'Low effort',
  'trust.tag.PAYS_ON_TIME': 'Pays on time',
  'trust.tag.GOOD_PRODUCT': 'Good product',
  'trust.tag.FAST_REPLY': 'Fast reply',
  'trust.tag.CLEAR_TERMS': 'Clear terms',
  'trust.tag.FAST_SHIPPING': 'Fast shipping',
  'trust.tag.LATE_PAYMENT': 'Late payment',
  'trust.tag.SLOW_REPLY': 'Slow reply',
  'trust.tag.MANY_RETURNS': 'Many returns',
  'trust.board.title': 'Monthly leaderboard',
  'trust.board.hint': 'Opted-in creators ranked by this month’s delivered sales. No amounts are shown.',
  'trust.board.optIn': 'Show me on the leaderboard',
  'trust.board.optOut': 'Leave the leaderboard',
  'trust.board.mine': 'You are #{rank} of {of} this month.',
  'trust.board.mineNone': 'You will appear after your first delivered order this month.',
  'trust.board.empty': 'Nobody on the board yet this month.',
  'trust.board.orders': '{band} orders',
};

export const trustBn: Record<keyof typeof trustEn, string> = {
  'nav.studioLevel': 'লেভেল ও রিভিউ',
  'trust.studio.title': 'লেভেল ও রিভিউ',
  'trust.studio.subtitle': 'ডেলিভারি হওয়া অর্ডারে আপনার লেভেল বাড়ে। দুই পক্ষ রিভিউ দিলে, বা ১৪ দিন পর সেলারদের রিভিউ দেখা যায়।',
  'trust.seller.title': 'রিভিউ ও ব্যাজ',
  'trust.seller.subtitle': 'ক্রিয়েটররা আপনার ডিলের রিভিউ দেন; পেমেন্ট, ডেলিভারি ও উত্তরের গতি থেকে ব্যাজ আসে।',
  'trust.seller.link': 'রিভিউ ও ব্যাজ',
  'trust.nightly': 'প্রতি রাতে হালনাগাদ হয়।',
  'trust.notYet': 'আজ রাতের হালনাগাদের পর আপনার সংখ্যাগুলো দেখা যাবে।',
  'trust.level': 'লেভেল {level}',
  'trust.level.NEW': 'নতুন',
  'trust.level.RISING': 'রাইজিং',
  'trust.level.PRO': 'প্রো',
  'trust.level.STAR': 'স্টার',
  'trust.level.unlocks.1': 'OPEN ডিল নিতে পারেন।',
  'trust.level.unlocks.2': 'সেলারের অটো-অনুমোদন আপনাকে নেয়।',
  'trust.level.unlocks.3': 'প্রিমিয়াম ডিল (লেভেল ৩ ও তার বেশি)।',
  'trust.level.unlocks.4': 'স্টোরফ্রন্টে ফিচার্ড জায়গা।',
  'trust.level.next': 'পরের ধাপ: লেভেল {level} ({name})',
  'trust.level.toGo': 'আরও {count}টি ডেলিভারি হওয়া অর্ডার',
  'trust.level.rate': 'ডেলিভারি হার (নিম্নসীমা) অন্তত {rate}%',
  'trust.level.disputes': 'আপনার বিরুদ্ধে সর্বোচ্চ {count}টি গৃহীত অভিযোগ',
  'trust.level.top': 'আপনি সর্বোচ্চ লেভেলে আছেন।',
  'trust.level.numbers': 'ডেলিভারি {delivered} · ডেলিভারি হয়নি {failed} · গৃহীত অভিযোগ {upheld}',
  'trust.level.history': 'লেভেল পরিবর্তন',
  'trust.level.change': 'লেভেল {from} → {to}',
  'trust.rating': 'রেটিং',
  'trust.rating.value': '{count}টি রিভিউ থেকে {rating}',
  'trust.rating.none': 'এখনো কোনো রিভিউ নেই',
  'trust.badges': 'ব্যাজ',
  'trust.badges.none': 'এখনো কোনো ব্যাজ নেই।',
  'trust.badge.PAYS_ON_TIME': 'সময়মতো পেমেন্ট',
  'trust.badge.HIGH_DELIVERY': 'উঁচু ডেলিভারি',
  'trust.badge.FAST_REPLY': 'দ্রুত উত্তর',
  'trust.badge.how.PAYS_ON_TIME': '{needed}টির মধ্যে {done}টি স্টেটমেন্ট {days} দিনের মধ্যে পরিশোধ',
  'trust.badge.how.PAYS_ON_TIME.overdue': 'কোনো স্টেটমেন্ট বকেয়া থাকলে এটি দেখানো হয় না।',
  'trust.badge.how.HIGH_DELIVERY': '১৮০ দিনে {needed}টির মধ্যে {parcels}টি পার্সেল',
  'trust.badge.how.FAST_REPLY': '{needed}টির মধ্যে {threads}টি চ্যাট; প্রথম উত্তরের মধ্যমা {minutes}',
  'trust.badge.minutes': '{minutes} মিনিট',
  'trust.badge.noReply': '—',
  'trust.deliveredBand': 'ডেলিভারি হার: {band}',
  'trust.reviews.pending': 'আপনার রিভিউর অপেক্ষায়',
  'trust.reviews.pendingEmpty': 'রিভিউ দেওয়ার কিছু নেই। ডিল শেষ হলে, বা প্রথম পেমেন্টের ১৪ দিন পর রিভিউ দেওয়া যায়।',
  'trust.reviews.closes': 'আর {days} দিন বাকি',
  'trust.reviews.write': 'রিভিউ লিখুন',
  'trust.reviews.received': 'আপনি যে রিভিউ পেয়েছেন',
  'trust.reviews.receivedEmpty': 'এখনো কোনো রিভিউ নেই।',
  'trust.reviews.given': 'আপনার লেখা রিভিউ',
  'trust.reviews.givenEmpty': 'আপনি এখনো কোনো রিভিউ লেখেননি।',
  'trust.reviews.blind': 'দুই পক্ষ রিভিউ দিলে, বা ১৪ দিন শেষ হলে দেখা যাবে।',
  'trust.reviews.masked': 'যোগাযোগের তথ্য লুকানো হয়েছে।',
  'trust.reviews.off': 'রিভিউ এখনো চালু হয়নি।',
  'trust.form.stars': 'তারা',
  'trust.form.tags': 'যা চোখে পড়েছে (সর্বোচ্চ ৫টি)',
  'trust.form.text': 'দু-এক কথা (ঐচ্ছিক)',
  'trust.form.send': 'রিভিউ পাঠান',
  'trust.form.final': 'রিভিউ পাঠানোর পর বদলানো যায় না। দুই পক্ষ লিখলে, বা ১৪ দিন পর অন্য পক্ষ দেখবেন।',
  'trust.form.cancel': 'বাতিল',
  'trust.tag.GREAT_CONTENT': 'চমৎকার কনটেন্ট',
  'trust.tag.ON_BRIEF': 'নির্দেশনা মেনেছেন',
  'trust.tag.POSTED_ON_TIME': 'সময়মতো পোস্ট',
  'trust.tag.REAL_BUYERS': 'আসল ক্রেতা',
  'trust.tag.EASY_TO_WORK_WITH': 'কাজ করা সহজ',
  'trust.tag.SLOW_TO_POST': 'পোস্টে দেরি',
  'trust.tag.OFF_BRIEF': 'নির্দেশনার বাইরে',
  'trust.tag.LOW_EFFORT': 'কম চেষ্টা',
  'trust.tag.PAYS_ON_TIME': 'সময়মতো পেমেন্ট',
  'trust.tag.GOOD_PRODUCT': 'ভালো পণ্য',
  'trust.tag.FAST_REPLY': 'দ্রুত উত্তর',
  'trust.tag.CLEAR_TERMS': 'পরিষ্কার শর্ত',
  'trust.tag.FAST_SHIPPING': 'দ্রুত ডেলিভারি',
  'trust.tag.LATE_PAYMENT': 'দেরিতে পেমেন্ট',
  'trust.tag.SLOW_REPLY': 'ধীর উত্তর',
  'trust.tag.MANY_RETURNS': 'অনেক রিটার্ন',
  'trust.board.title': 'মাসিক লিডারবোর্ড',
  'trust.board.hint': 'যাঁরা যোগ দিয়েছেন, তাঁদের এই মাসের ডেলিভারি হওয়া বিক্রি অনুযায়ী ক্রম। কোনো টাকার অঙ্ক দেখানো হয় না।',
  'trust.board.optIn': 'আমাকে লিডারবোর্ডে দেখান',
  'trust.board.optOut': 'লিডারবোর্ড থেকে সরে যান',
  'trust.board.mine': 'এই মাসে {of} জনের মধ্যে আপনি #{rank}।',
  'trust.board.mineNone': 'এই মাসে প্রথম ডেলিভারি হওয়া অর্ডারের পর আপনি দেখা যাবেন।',
  'trust.board.empty': 'এই মাসে বোর্ডে এখনো কেউ নেই।',
  'trust.board.orders': '{band} অর্ডার',
};
