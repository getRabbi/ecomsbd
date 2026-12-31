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
export const REPLY_MAX = 300;
/** From this many reviews a rating is no longer "New" (mirrors PUBLIC_MIN_REVIEWS). */
export const SETTLED_REVIEWS = 5;
/** Mirrors `ReportReason` in `backend/app/reviews/models.py`. */
export const REPORT_REASONS = ['ABUSE', 'PRIVATE_INFO', 'FAKE', 'WRONG_DEAL'] as const;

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
  /** What staff decided; the text is `null` unless VISIBLE. */
  moderation?: 'VISIBLE' | 'TEXT_HIDDEN' | 'REMOVED';
  reply?: { text: string; text_masked: boolean; at: string } | null;
  /** What the reviewed side may still do. */
  can_reply?: boolean;
  can_report?: boolean;
  reported?: boolean;
  deal?: { title_en?: string | null; title_bn?: string | null };
  counterpart?: { name?: string; handle?: string | null };
}

/** The plain average and its count, as cards carry them (absent from an older API). */
export interface CardRating {
  rating_avg?: string | null;
  reviews?: number;
}

/** One review as other people read it: no name, job, id or day. */
export interface ReaderReview {
  stars: number;
  tags: string[];
  text: string | null;
  text_hidden: boolean;
  /** `2026-12` */
  month: string;
  author_kind: { side: Side; category: string | null };
  work: 'HIRE' | 'DEAL';
  reply: string | null;
}

export interface ReviewSummary {
  rating_avg: string | null;
  count: number;
  bars: Record<string, number>;
  top_tags: { tag: string; count: number }[];
  is_new: boolean;
}

export interface ReaderPage {
  summary: ReviewSummary;
  items: ReaderReview[];
  next_cursor: string | null;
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

export interface PendingHire {
  hire_id: string;
  title: string;
  opens_at: string;
  closes_at: string;
  tags: string[];
  counterpart?: { name?: string; handle?: string | null };
}

export interface PendingReviewsAnswer {
  enabled: boolean;
  items: PendingReview[];
  hire_items?: PendingHire[];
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
  rating_avg?: string | null;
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
  rating_avg?: string | null;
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

/** `4.8`, in the reader's digits. */
export function ratingText(average: string | number, locale: string): string {
  return new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD', { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(Number(average));
}

/** `2026-12` → "Dec 2026". */
export function monthText(month: string, locale: string): string {
  return new Date(`${month}-15T00:00:00Z`).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' });
}

/** Where a deal's review notice leads: that deal among `list`, its reviews open. `null` for any other notice. */
export function dealReviewHref(list: string | undefined, target?: { event?: string; contract_id?: string }): string | null {
  if (!list || !target?.contract_id || !target.event?.startsWith('REVIEW')) return null;
  return `${list}${list.includes('?') ? '&' : '?'}reviews=${encodeURIComponent(target.contract_id)}`;
}

export type PendingJob =
  | ({ kind: 'DEAL'; id: string } & PendingReview)
  | ({ kind: 'HIRE'; id: string } & PendingHire);

/** Deals and hires waiting for a review in one list, the soonest to close first. */
export function pendingJobs(answer: PendingReviewsAnswer): PendingJob[] {
  return [
    ...answer.items.map((item): PendingJob => ({ kind: 'DEAL', id: item.contract_id, ...item })),
    ...(answer.hire_items ?? []).map((item): PendingJob => ({ kind: 'HIRE', id: item.hire_id, ...item })),
  ].sort((a, b) => Date.parse(a.closes_at) - Date.parse(b.closes_at));
}

/** Days left (rounded up) before a review window closes; 0 once closed. */
export function daysLeft(closesAt: string | null, now: Date = new Date()): number {
  if (!closesAt) return 0;
  const ms = new Date(closesAt).getTime() - now.getTime();
  return ms <= 0 ? 0 : Math.ceil(ms / 86_400_000);
}

export const trustEn = {
  'nav.reviews': 'Reviews',
  'nav.studioLevel': 'Level',
  'trust.studio.title': 'Level',
  'trust.studio.subtitle': 'Your level grows with delivered orders.',
  'trust.studio.reviews': 'What shops say about your work. A review can be read once both sides wrote one, or after 14 days.',
  'trust.studio.toReviews': 'See your reviews',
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
  'trust.rating.value': '{rating} from {count} {count|review|reviews}',
  'trust.rating.none': 'No reviews yet',
  'trust.rating.say': '{rating} of 5 stars, {count} {count|review|reviews}',
  'trust.stars.say': '{n} of 5 stars',
  'trust.new': 'New',
  'trust.by.shop': 'A shop',
  'trust.by.shopOf': 'A shop: {category}',
  'trust.by.creator': 'A creator',
  'trust.by.creatorOf': 'A creator: {category}',
  'trust.more': 'Show more',
  'trust.mostSaid': 'Most said',
  'trust.textHidden': 'Our staff hid the text. The stars still count.',
  'trust.removed': 'Our staff removed this review. It counts nowhere.',
  'trust.reply': 'Reply',
  'trust.reply.theirs': 'Reply from the reviewed side',
  'trust.reply.text': 'Your reply',
  'trust.reply.final': 'One reply, and it is final. Everyone who reads the review reads it too.',
  'trust.reply.send': 'Send reply',
  'trust.report': 'Report',
  'trust.report.why': 'What is wrong with it?',
  'trust.report.ABUSE': 'It is abusive',
  'trust.report.PRIVATE_INFO': 'It shows private information',
  'trust.report.FAKE': 'It is fake',
  'trust.report.WRONG_DEAL': 'It is about another job',
  'trust.report.note': 'Tell our staff more (optional)',
  'trust.report.hint': 'Our staff read it and decide. A low rating is not a reason to remove a review.',
  'trust.report.send': 'Send report',
  'trust.reported': 'You reported this review. Our staff will decide.',
  'trust.deal.show': 'Reviews',
  'trust.deal.notYet': 'You can review this deal when it ends, or 14 days after its first payment.',
  'trust.toWrite': 'Reviews to write ({n})',
  'trust.toWriteCta': 'Write',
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
  'trust.reviews.pendingEmpty': 'Nothing to review. A hire opens for reviews when it is paid. A deal opens when it ends, or 14 days after its first payment.',
  'trust.reviews.closes': '{days} {days|day|days} left',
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
  'nav.reviews': 'রিভিউ',
  'nav.studioLevel': 'লেভেল',
  'trust.studio.title': 'লেভেল',
  'trust.studio.subtitle': 'ডেলিভারি হওয়া অর্ডারে আপনার লেভেল বাড়ে।',
  'trust.studio.reviews': 'আপনার কাজ নিয়ে শপগুলো যা বলে। দুই পক্ষ রিভিউ দিলে, বা ১৪ দিন পর রিভিউ পড়া যায়।',
  'trust.studio.toReviews': 'আপনার রিভিউ দেখুন',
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
  'trust.rating.say': '৫ তারার মধ্যে {rating}, {count}টি রিভিউ',
  'trust.stars.say': '৫ তারার মধ্যে {n}',
  'trust.new': 'নতুন',
  'trust.by.shop': 'একটি শপ',
  'trust.by.shopOf': 'একটি শপ: {category}',
  'trust.by.creator': 'একজন ক্রিয়েটর',
  'trust.by.creatorOf': 'একজন ক্রিয়েটর: {category}',
  'trust.more': 'আরও দেখুন',
  'trust.mostSaid': 'বেশি বলা হয়েছে',
  'trust.textHidden': 'আমাদের কর্মীরা লেখাটি লুকিয়েছেন। তারাগুলো গণনায় আছে।',
  'trust.removed': 'আমাদের কর্মীরা রিভিউটি সরিয়েছেন। এটি কোথাও গণনা হয় না।',
  'trust.reply': 'উত্তর দিন',
  'trust.reply.theirs': 'যাঁর রিভিউ, তাঁর উত্তর',
  'trust.reply.text': 'আপনার উত্তর',
  'trust.reply.final': 'একবারই উত্তর দেওয়া যায়, পরে বদলানো যায় না। যাঁরা রিভিউ পড়েন, তাঁরা উত্তরও পড়েন।',
  'trust.reply.send': 'উত্তর পাঠান',
  'trust.report': 'রিপোর্ট করুন',
  'trust.report.why': 'এতে কী সমস্যা?',
  'trust.report.ABUSE': 'এটি অপমানজনক',
  'trust.report.PRIVATE_INFO': 'এতে ব্যক্তিগত তথ্য আছে',
  'trust.report.FAKE': 'এটি ভুয়া',
  'trust.report.WRONG_DEAL': 'এটি অন্য কাজের রিভিউ',
  'trust.report.note': 'আমাদের কর্মীদের আরও জানান (ঐচ্ছিক)',
  'trust.report.hint': 'আমাদের কর্মীরা পড়ে সিদ্ধান্ত নেন। কম রেটিং রিভিউ সরানোর কারণ নয়।',
  'trust.report.send': 'রিপোর্ট পাঠান',
  'trust.reported': 'আপনি রিভিউটি রিপোর্ট করেছেন। আমাদের কর্মীরা সিদ্ধান্ত নেবেন।',
  'trust.deal.show': 'রিভিউ',
  'trust.deal.notYet': 'ডিল শেষ হলে, বা প্রথম পেমেন্টের ১৪ দিন পর রিভিউ দেওয়া যায়।',
  'trust.toWrite': '{n}টি রিভিউ লেখা বাকি',
  'trust.toWriteCta': 'লিখুন',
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
  'trust.reviews.pendingEmpty': 'রিভিউ দেওয়ার কিছু নেই। হায়ারের টাকা মিটে গেলে রিভিউ দেওয়া যায়। ডিল শেষ হলে, বা প্রথম পেমেন্টের ১৪ দিন পর।',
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

/** My work has a tab for each: what waits for a yes or a no is not among the running deals. */
export function workNoticeHref(event = ''): string | null {
  const tab = event.startsWith('INVITE') ? 'offers' : event.startsWith('APPLICATION') ? 'applications' : event.startsWith('SAMPLE') ? 'samples' : null;
  return tab && `/studio/work?tab=${tab}`;
}
