/**
 * A TrxID from bKash / Nagad (V4 WP2.5), for SMS and call packs: types, copy and rules.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type
 * stripping. The server decides whether packs are on sale
 * (`GET /v1/billing/packs`) and re-checks everything on submit; nothing here
 * grants anything.
 */

export type PaymentMethod = 'BKASH' | 'NAGAD';
export type SubmissionState = 'SUBMITTED' | 'APPROVED' | 'REJECTED';

export interface ReceivingAccount {
  method: PaymentMethod;
  number: string;
  label: string;
}

/** What a list may name: also ways of paying that this file does not know yet. */
export type AnyMethod = PaymentMethod | 'EPS' | (string & {});

export interface ManualPaymentSubmission {
  id: string;
  /** PLAN, CREDIT_PACK, MARKET_FEE or BALANCE. */
  purpose?: string;
  /** Set when it paid for an SMS or call pack. */
  pack_code: string | null;
  amount: { amount_paisa: number; currency: string };
  method: AnyMethod;
  payer_number_masked: string;
  trx_id: string;
  state: SubmissionState;
  reason: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export const manualPaymentEn = {
  'mp.method': 'Paid with',
  'mp.payer': 'Number you sent from',
  'mp.trx': 'TrxID',
  'mp.trxHint': 'The transaction ID in the bKash / Nagad confirmation message, e.g. 8N7A6D5C4B.',
  'mp.invalid': 'Check the highlighted fields.',
  'mp.history': 'Your payments',
  'mp.state.SUBMITTED': 'Waiting for check',
  'mp.state.APPROVED': 'Approved',
  'mp.state.REJECTED': 'Not approved',
  'mp.why': 'Reason: {reason}',
  'mp.errUsed': 'This TrxID has already been submitted.',
  'mp.errTrx': 'A TrxID is 6 to 20 letters and digits.',
  'mp.errUnavailable': 'Paying by bKash or Nagad is not available right now.',
  'mp.bkash': 'bKash',
  'mp.nagad': 'Nagad',
  'mp.eps': 'Online payment (EPS)',
  'mp.balance': 'From your balance',
  'mp.other': 'Another way of paying',
} as const;

export type ManualPaymentKey = keyof typeof manualPaymentEn;

export const manualPaymentBn: Record<ManualPaymentKey, string> = {
  'mp.method': 'যেভাবে পাঠিয়েছেন',
  'mp.payer': 'যে নম্বর থেকে পাঠিয়েছেন',
  'mp.trx': 'TrxID',
  'mp.trxHint': 'বিকাশ / নগদের কনফার্মেশন মেসেজে থাকা ট্রানজেকশন আইডি, যেমন 8N7A6D5C4B।',
  'mp.invalid': 'চিহ্নিত ঘরগুলো ঠিক করুন।',
  'mp.history': 'আপনার পেমেন্ট',
  'mp.state.SUBMITTED': 'যাচাইয়ের অপেক্ষায়',
  'mp.state.APPROVED': 'গ্রহণ করা হয়েছে',
  'mp.state.REJECTED': 'গ্রহণ করা হয়নি',
  'mp.why': 'কারণ: {reason}',
  'mp.errUsed': 'এই TrxID আগেই জমা দেওয়া হয়েছে।',
  'mp.errTrx': 'TrxID ৬ থেকে ২০টি ইংরেজি অক্ষর ও সংখ্যা হয়।',
  'mp.errUnavailable': 'এখন বিকাশ বা নগদে পেমেন্ট নেওয়া যাচ্ছে না।',
  'mp.bkash': 'বিকাশ',
  'mp.nagad': 'নগদ',
  'mp.eps': 'অনলাইন পেমেন্ট (EPS)',
  'mp.balance': 'আপনার ব্যালেন্স থেকে',
  'mp.other': 'অন্যভাবে পেমেন্ট',
};

/** `৳597` / `৳1,250.50` from integer paisa. */
export function formatTaka(paisa: number): string {
  const taka = Math.floor(paisa / 100);
  const rest = paisa % 100;
  const whole = taka.toLocaleString('en-US');
  return rest ? `৳${whole}.${String(rest).padStart(2, '0')}` : `৳${whole}`;
}

const BANGLA_DIGITS = '০১২৩৪৫৬৭৮৯';

function asciiDigits(value: string): string {
  return value.replace(/[০-৯]/g, (digit) => String(BANGLA_DIGITS.indexOf(digit)));
}

/** What the server will store: upper-case, Bangla digits folded, no spaces or dashes. */
export function cleanTrx(raw: string): string {
  return asciiDigits(raw).replace(/[\s-]+/g, '').toUpperCase();
}

export function isTrx(raw: string): boolean {
  return /^[A-Z0-9]{6,20}$/.test(cleanTrx(raw));
}

export function isBdMobile(raw: string): boolean {
  const compact = asciiDigits(raw).replace(/[\s-]/g, '');
  return /^(?:\+?88)?01[3-9]\d{8}$/.test(compact);
}

/** The copy for a refused submit, from the API's `details.code`. */
export function refusalKey(details: Record<string, unknown> | null): ManualPaymentKey | null {
  switch (details?.code) {
    case 'TRX_ID_ALREADY_USED':
      return 'mp.errUsed';
    case 'TRX_ID_INVALID':
      return 'mp.errTrx';
    case 'MANUAL_PAYMENT_UNAVAILABLE':
      return 'mp.errUnavailable';
    default:
      return null;
  }
}

export function stateKey(state: SubmissionState): ManualPaymentKey {
  return `mp.state.${state}`;
}

/** A method this file does not know is never called bKash. */
export function methodKey(method: AnyMethod): ManualPaymentKey {
  switch (method) {
    case 'BKASH':
      return 'mp.bkash';
    case 'NAGAD':
      return 'mp.nagad';
    case 'EPS':
      return 'mp.eps';
    case 'BALANCE':
      return 'mp.balance';
    default:
      return 'mp.other';
  }
}
