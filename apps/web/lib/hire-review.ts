/**
 * V6 WP-H6.1 on the web: reviews of a hire (spec §2.10.9) on V5's double-blind rules.
 * Mirrors `backend/app/hires/reviews.py` and `HIRE_TAGS` in `backend/app/reviews/trust.py`;
 * the tests read those files.
 */
import { daysLeft, type ReviewState, type ReviewView, type Side } from './market-trust.ts';

export const HIRE_REVIEW_TAGS: Record<Side, readonly string[]> = {
  SELLER: [
    'GREAT_CONTENT', 'ON_BRIEF', 'POSTED_ON_TIME', 'GOOD_RESULTS', 'EASY_TO_WORK_WITH', 'SLOW_TO_POST', 'OFF_BRIEF',
    'LOW_EFFORT',
  ],
  CREATOR: [
    'PAYS_ON_TIME', 'GOOD_PRODUCT', 'FAST_REPLY', 'CLEAR_BRIEF', 'FAIR_CHANGES', 'LATE_PAYMENT', 'SLOW_REPLY',
    'MANY_CHANGES',
  ],
};

export interface HireReview {
  state: ReviewState;
  opens_at: string | null;
  closes_at: string | null;
  can_write: boolean;
  tags: string[];
  mine: ReviewView | null;
  theirs_submitted: boolean;
  theirs: ReviewView | null;
  enabled: boolean;
}

/** What the card says about the window; `null` = no card (nothing to review yet). */
export function reviewLine(review: HireReview | null | undefined, now = new Date()): { key: string; n: number } | null {
  if (!review || review.state === 'NOT_YET') return null;
  if (!review.enabled && !review.mine && !review.theirs) return null;
  if (review.mine && review.theirs) return { key: 'hire.rv.both', n: 0 };
  if (review.state === 'CLOSED') return { key: 'hire.rv.closed', n: 0 };
  const n = daysLeft(review.closes_at, now);
  if (review.mine) return { key: 'hire.rv.waiting', n };
  return { key: review.theirs_submitted ? 'hire.rv.theirs' : 'hire.rv.open', n };
}

export const hireReviewEn = {
  'hire.rv.title': 'Reviews',
  'hire.rv.open': 'How was it? You have {n} {n|day|days} to write a review.',
  'hire.rv.theirs': 'They wrote a review. Write yours to read it; {n} {n|day|days} left.',
  'hire.rv.waiting': 'You will see their review when they write one, or in {n} {n|day|days}.',
  'hire.rv.both': 'Both sides wrote a review.',
  'hire.rv.closed': 'The 14 days for reviews are over.',
  'hire.rv.mine': 'Your review',
  'hire.rv.received': 'Their review',
  'trust.tag.GOOD_RESULTS': 'Good results',
  'trust.tag.CLEAR_BRIEF': 'Clear brief',
  'trust.tag.FAIR_CHANGES': 'Fair change requests',
  'trust.tag.MANY_CHANGES': 'Too many changes',
} as const;

export const hireReviewBn: Record<keyof typeof hireReviewEn, string> = {
  'hire.rv.title': 'রিভিউ',
  'hire.rv.open': 'কাজটি কেমন হলো? রিভিউ লিখতে আর {n} দিন আছে।',
  'hire.rv.theirs': 'অন্য পক্ষ রিভিউ দিয়েছেন। আপনারটি লিখলে পড়তে পারবেন; আর {n} দিন বাকি।',
  'hire.rv.waiting': 'অন্য পক্ষ রিভিউ লিখলে, বা {n} দিন পর, সেটি দেখবেন।',
  'hire.rv.both': 'দুই পক্ষই রিভিউ দিয়েছেন।',
  'hire.rv.closed': 'রিভিউ দেওয়ার ১৪ দিন শেষ।',
  'hire.rv.mine': 'আপনার রিভিউ',
  'hire.rv.received': 'অন্য পক্ষের রিভিউ',
  'trust.tag.GOOD_RESULTS': 'ভালো ফলাফল',
  'trust.tag.CLEAR_BRIEF': 'পরিষ্কার ব্রিফ',
  'trust.tag.FAIR_CHANGES': 'ন্যায্য সংশোধন চেয়েছেন',
  'trust.tag.MANY_CHANGES': 'অতিরিক্ত সংশোধন',
};
