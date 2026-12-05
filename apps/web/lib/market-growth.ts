/**
 * V5 WP-M6.3 in the workstation: creator referrals (link, boost, list) and
 * smart replies in deal chat. Self-contained (no value imports) so `npm test`
 * loads it with Node's type stripping.
 */

export type ReferralState = 'PENDING' | 'QUALIFIED' | 'REWARDED' | 'VOID';

export const REFERRAL_STATES: readonly ReferralState[] = ['PENDING', 'QUALIFIED', 'REWARDED', 'VOID'];

/** `GET /v1/market/creator/referrals`. */
export interface ReferralSummary {
  code: string | null;
  path: string | null;
  boost_until: string | null;
  boost_days: number;
  counts: Record<ReferralState, number>;
  items: {
    id: string;
    handle: string | null;
    state: ReferralState;
    created_at: string;
    rewarded_at: string | null;
    reward_until: string | null;
  }[];
}

/** Where the public network lives (decision M12). */
export const NETWORK = 'https://ecomsbd.com';
/** Where a `?ref=` waits between `/earn` (or sign-in) and creating the workspace. */
export const REF_STORAGE_KEY = 'ecomsbd.creatorRef';
const HANDLE = /^[a-z0-9_.]{3,24}$/;

/** A referral code as the API reads it: a handle, `@` and case ignored; else null. */
export function cleanRef(raw: string | null | undefined): string | null {
  const value = (raw ?? '').trim().replace(/^@/, '').toLowerCase();
  return HANDLE.test(value) ? value : null;
}

export function referralUrl(code: string): string {
  return `${NETWORK}/earn?ref=${encodeURIComponent(code)}`;
}

/** The Studio link from `/earn`, carrying the code when there is one. */
export function studioHref(appOrigin: string, ref: string | null | undefined): string {
  const code = cleanRef(ref);
  return code ? `${appOrigin}/studio?ref=${encodeURIComponent(code)}` : `${appOrigin}/studio`;
}

interface KeyValueStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** Keep a `?ref=` from the address (if any); answer the code to send. */
export function rememberRef(search: string, store: KeyValueStore | null): string | null {
  const fromUrl = cleanRef(new URLSearchParams(search).get('ref'));
  if (fromUrl && store) {
    store.setItem(REF_STORAGE_KEY, fromUrl);
  }
  return fromUrl ?? cleanRef(store?.getItem(REF_STORAGE_KEY));
}

export function forgetRef(store: KeyValueStore | null): void {
  store?.removeItem(REF_STORAGE_KEY);
}

/** Whether the boost is on now. */
export function boostActive(until: string | null, now: Date = new Date()): boolean {
  return until !== null && new Date(until).getTime() > now.getTime();
}

export const growthEn = {
  'growth.ref.title': 'Invite creators',
  'growth.ref.body':
    'Share your link. When a creator who joined from it makes a delivered sale that passes its hold, your profile is shown a little more to sellers for {days} days. No money changes hands.',
  'growth.ref.noCode': 'Finish your profile (handle and terms) to get your link.',
  'growth.ref.copy': 'Copy link',
  'growth.ref.copied': 'Copied',
  'growth.ref.boostOn': 'Boost on until {date}',
  'growth.ref.boostOff': 'No boost right now',
  'growth.ref.invited': 'Joined from your link: {count}',
  'growth.ref.unnamed': 'Still setting up',
  'growth.ref.state.PENDING': 'Waiting for a delivered sale',
  'growth.ref.state.QUALIFIED': 'Qualified',
  'growth.ref.state.REWARDED': 'Boost earned',
  'growth.ref.state.VOID': 'Expired',
  'growth.reply.suggest': 'Suggest replies',
  'growth.reply.loading': 'Thinking…',
  'growth.reply.none': 'No suggestion right now. Write your own.',
  'growth.reply.hint': 'Tap one to put it in the box. Nothing is sent until you press Send.',
} as const;

export type GrowthKey = keyof typeof growthEn;

export const growthBn: Record<GrowthKey, string> = {
  'growth.ref.title': 'ক্রিয়েটরদের আমন্ত্রণ জানান',
  'growth.ref.body':
    'আপনার লিংক শেয়ার করুন। এই লিংক থেকে যোগ দেওয়া কোনো ক্রিয়েটরের ডেলিভারি হওয়া বিক্রি হোল্ড পার হলে, {days} দিন সেলারদের কাছে আপনার প্রোফাইল একটু বেশি দেখানো হবে। কোনো টাকা লেনদেন হয় না।',
  'growth.ref.noCode': 'লিংক পেতে প্রোফাইল শেষ করুন (হ্যান্ডেল ও শর্ত)।',
  'growth.ref.copy': 'লিংক কপি করুন',
  'growth.ref.copied': 'কপি হয়েছে',
  'growth.ref.boostOn': '{date} পর্যন্ত বুস্ট চালু',
  'growth.ref.boostOff': 'এখন কোনো বুস্ট নেই',
  'growth.ref.invited': 'আপনার লিংক থেকে যোগ দিয়েছেন: {count}',
  'growth.ref.unnamed': 'এখনো সেটআপ করছেন',
  'growth.ref.state.PENDING': 'ডেলিভারি হওয়া বিক্রির অপেক্ষায়',
  'growth.ref.state.QUALIFIED': 'যোগ্য',
  'growth.ref.state.REWARDED': 'বুস্ট পেয়েছেন',
  'growth.ref.state.VOID': 'মেয়াদ শেষ',
  'growth.reply.suggest': 'উত্তর সাজেস্ট করুন',
  'growth.reply.loading': 'ভাবছি…',
  'growth.reply.none': 'এখন কোনো সাজেশন নেই। নিজে লিখুন।',
  'growth.reply.hint': 'একটিতে ট্যাপ করলে বক্সে বসবে। Send না চাপা পর্যন্ত কিছু পাঠানো হয় না।',
};
