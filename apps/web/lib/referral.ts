/**
 * Refer a shop (V4 WP7.4): types, copy and the code rules.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type
 * stripping. The server decides whether referrals are offered at all
 * (`GET /v1/referrals`), checks every code and gives the reward; nothing here
 * gives anything. What the reward is comes from the running promotion.
 */

export type ReferralState = 'PENDING' | 'REWARDED' | 'VOID';
export type CreditState = 'PENDING' | 'GRANTED' | 'HELD';

export interface ReferredBy {
  code: string;
  state: ReferralState;
  credit_state: CreditState;
  applied_at: string;
  rewarded_at: string | null;
}

export interface ReferralRow {
  id: string;
  state: ReferralState;
  credit_state: CreditState;
  joined_at: string;
  rewarded_at: string | null;
}

/** The running referral promotion. */
export interface ReferralReward {
  name_en: string;
  name_bn: string;
  rule_en: string;
  rule_bn: string;
  cap_paisa: number;
  min_deal_paisa: number;
  ends_at: string;
}

export interface ReferralOverview {
  available: boolean;
  unavailable_reason: string | null;
  reward: ReferralReward | null;
  code: string | null;
  referred_by: ReferredBy | null;
  referrals: ReferralRow[];
}

export const referralEn = {
  'ref.title': 'Refer a shop',
  'ref.intro': 'Share your code with another shop. When their first creator deal of {min} or more is done, you each get one deal without the ecomsbd fee, up to {cap}.',
  'ref.yourCode': 'Your code',
  'ref.makeCode': 'Get my code',
  'ref.copy': 'Copy',
  'ref.copied': 'Copied',
  'ref.share': 'Use my code {code} on ecomsbd. After your first creator deal we each get one deal without the ecomsbd fee.',
  'ref.joined': 'Shops that joined with your code',
  'ref.none': 'No shop has used your code yet.',
  'ref.joinedOn': 'Joined {date}',
  'ref.state.PENDING': 'Waiting for their first deal',
  'ref.state.REWARDED': 'First deal done',
  'ref.state.VOID': 'Not eligible',
  'ref.credit.PENDING': 'Your reward: waiting',
  'ref.credit.GRANTED': 'Your reward: ready for your next deal',
  'ref.credit.HELD': 'Your reward: our team is checking it',
  'ref.haveCode': 'Have a code from another shop or a creator?',
  'ref.haveHint': 'Enter it before your first creator deal is done. A creator’s code is their @name.',
  'ref.apply': 'Use code',
  'ref.applying': 'Checking…',
  'ref.usedCode': 'You joined with code {code}.',
  'ref.errInvalid': 'Write the 8 letters and digits of a shop’s code, or a creator’s @name.',
  'ref.errUnknown': 'Nobody has this code.',
  'ref.errOwn': 'This is your own shop’s code.',
  'ref.errSameOwner': 'Both shops have the same owner.',
  'ref.errCycle': 'That shop joined with your code.',
  'ref.errAlready': 'This shop already used a code.',
  'ref.errPaid': 'A code can only be used before the first creator deal is done.',
  'ref.errUnavailable': 'Referrals are not available right now.',
} as const;

export type ReferralKey = keyof typeof referralEn;

export const referralBn: Record<ReferralKey, string> = {
  'ref.title': 'অন্য দোকানকে রেফার করুন',
  'ref.intro': 'আপনার কোড অন্য দোকানকে দিন। তাদের প্রথম {min} বা বেশি টাকার ক্রিয়েটর ডিল শেষ হলে আপনারা দুজনেই একটি ডিলে ecomsbd ফি ছাড়া পাবেন, সর্বোচ্চ {cap}।',
  'ref.yourCode': 'আপনার কোড',
  'ref.makeCode': 'আমার কোড নিন',
  'ref.copy': 'কপি',
  'ref.copied': 'কপি হয়েছে',
  'ref.share': 'ecomsbd-এ আমার কোড {code} ব্যবহার করুন। আপনার প্রথম ক্রিয়েটর ডিলের পর আমরা দুজনেই একটি ডিলে ecomsbd ফি ছাড়া পাব।',
  'ref.joined': 'যে দোকানগুলো আপনার কোড দিয়ে যোগ দিয়েছে',
  'ref.none': 'এখনো কোনো দোকান আপনার কোড ব্যবহার করেনি।',
  'ref.joinedOn': '{date} তারিখে যোগ দিয়েছে',
  'ref.state.PENDING': 'তাদের প্রথম ডিলের অপেক্ষায়',
  'ref.state.REWARDED': 'প্রথম ডিল শেষ হয়েছে',
  'ref.state.VOID': 'প্রযোজ্য নয়',
  'ref.credit.PENDING': 'আপনার পুরস্কার: অপেক্ষায়',
  'ref.credit.GRANTED': 'আপনার পুরস্কার: পরের ডিলে পাবেন',
  'ref.credit.HELD': 'আপনার পুরস্কার: আমাদের টিম যাচাই করছে',
  'ref.haveCode': 'অন্য দোকান বা ক্রিয়েটরের কোড আছে?',
  'ref.haveHint': 'প্রথম ক্রিয়েটর ডিল শেষ হওয়ার আগে কোডটি লিখুন। ক্রিয়েটরের কোড হলো তার @নাম।',
  'ref.apply': 'কোড ব্যবহার করুন',
  'ref.applying': 'যাচাই হচ্ছে…',
  'ref.usedCode': 'আপনি {code} কোড দিয়ে যোগ দিয়েছেন।',
  'ref.errInvalid': 'দোকানের কোডের ৮টি অক্ষর ও সংখ্যা, অথবা ক্রিয়েটরের @নাম লিখুন।',
  'ref.errUnknown': 'এই কোড কারও নয়।',
  'ref.errOwn': 'এটি আপনার নিজের দোকানের কোড।',
  'ref.errSameOwner': 'দুই দোকানের মালিক একই।',
  'ref.errCycle': 'ওই দোকান আপনার কোড দিয়ে যোগ দিয়েছে।',
  'ref.errAlready': 'এই দোকান আগেই একটি কোড ব্যবহার করেছে।',
  'ref.errPaid': 'প্রথম ক্রিয়েটর ডিল শেষ হওয়ার আগেই শুধু কোড ব্যবহার করা যায়।',
  'ref.errUnavailable': 'এখন রেফারেল চালু নেই।',
};

const BANGLA_DIGITS = '০১২৩৪৫৬৭৮৯';

/** What the server will compare: a creator's `@name` as it is, or a shop's code in capitals,
 * Bangla digits folded, no spaces or dashes. */
export function cleanCode(raw: string): string {
  if (raw.trim().startsWith('@')) return raw.trim().toLowerCase();
  return raw
    .replace(/[০-৯]/g, (digit) => String(BANGLA_DIGITS.indexOf(digit)))
    .replace(/[\s-]+/g, '')
    .toUpperCase();
}

/** Eight characters from the server's alphabet (no 0/O, 1/I/L), or a creator's `@name`. */
export function isCode(raw: string): boolean {
  return /^(?:[ABCDEFGHJKMNPQRSTUVWXYZ2-9]{8}|@[a-z0-9_.-]{2,31})$/.test(cleanCode(raw));
}

/** The copy for a refused code, from the API's `details.code`. */
export function refusalKey(details: Record<string, unknown> | null): ReferralKey | null {
  switch (details?.code) {
    case 'REFERRAL_CODE_INVALID':
      return 'ref.errInvalid';
    case 'REFERRAL_CODE_UNKNOWN':
      return 'ref.errUnknown';
    case 'REFERRAL_OWN_SHOP':
      return 'ref.errOwn';
    case 'REFERRAL_SAME_OWNER':
      return 'ref.errSameOwner';
    case 'REFERRAL_CYCLE':
      return 'ref.errCycle';
    case 'REFERRAL_ALREADY_APPLIED':
      return 'ref.errAlready';
    case 'REFERRAL_AFTER_FIRST_DEAL':
      return 'ref.errPaid';
    case 'REFERRALS_UNAVAILABLE':
      return 'ref.errUnavailable';
    default:
      return null;
  }
}

export function stateKey(state: ReferralState): ReferralKey {
  return `ref.state.${state}`;
}

export function creditKey(state: CreditState): ReferralKey {
  return `ref.credit.${state}`;
}
