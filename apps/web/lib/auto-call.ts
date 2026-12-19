/**
 * The order's customer confirmation and "Auto call now" (run 23).
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type
 * stripping. The server decides everything that matters: the action
 * (`POST /orders/{id}/confirmation/auto_call`, `order.write`) re-checks the
 * row, refuses a blocked customer, keeps the shop's quiet hours (the call waits
 * for them to end) and the customer's daily calls and the shop's call credit.
 * This file only chooses whether to show the button and what to say.
 */

export interface ConfirmationRow {
  id: string;
  state: string;
  reason_code: string | null;
  next_action_at: string | null;
}

export interface ConfirmationInfo {
  enabled: boolean;
  confirmation: ConfirmationRow | null;
  /** The shop has automatic calls (flag + its own switch). */
  auto_call?: boolean;
}

export interface AutoCallReply {
  confirmation: ConfirmationRow;
  /** The end of the shop's quiet hours when the call waits for them. */
  queued_until: string | null;
  already: boolean;
}

/** Whether "Auto call now" is offered for this confirmation. */
export function autoCallOffered(info: ConfirmationInfo | null | undefined, canWrite: boolean): boolean {
  const row = info?.confirmation;
  return Boolean(
    canWrite &&
      info?.enabled &&
      info.auto_call &&
      row &&
      row.state === 'SELLER_REVIEW' &&
      row.reason_code !== 'CUSTOMER_BLOCKED',
  );
}

const ERROR_CODES = new Set([
  'CONFIRMATION_CUSTOMER_BLOCKED',
  'CONFIRMATION_CALL_LIMIT',
  'NO_VOICE_CREDIT',
  'AUTO_CALLS_OFF',
  'CONFIRMATION_NOT_IN_REVIEW',
  'ORDER_NOT_DRAFT',
  'CUSTOMER_PHONE_MISSING',
]);

/** The string key for a refusal's `details.code`, or `null` (show the server's text). */
export function autoCallErrorKey(code: unknown): string | null {
  return typeof code === 'string' && ERROR_CODES.has(code) ? `ac.err.${code}` : null;
}

const STATES = new Set([
  'PENDING',
  'CALL_QUEUED',
  'CALLING',
  'NO_ANSWER',
  'SMS_LINK_SENT',
  'SELLER_REVIEW',
  'CONFIRMED',
  'CANCELLED',
  'SUPERSEDED',
]);
const REASONS = new Set([
  'CUSTOMER_BLOCKED',
  'HIGH_RISK',
  'HIGH_VALUE',
  'TRUSTED_REPEAT',
  'TRUSTED_NETWORK',
  'VERIFY_NEW',
  'SHOP_MANUAL',
  'CALL_EVERYONE',
]);

export function confirmationStateKey(state: string): string | null {
  return STATES.has(state) ? `ac.state.${state}` : null;
}

export function confirmationReasonKey(code: string | null): string | null {
  return code && REASONS.has(code) ? `ac.reason.${code}` : null;
}

export const autoCallEn = {
  'ac.title': 'Customer confirmation',
  'ac.why': 'Why',
  'ac.button': 'Auto call now',
  'ac.hint': 'The automatic call asks the customer to press 1 to confirm or 2 to cancel.',
  'ac.queued': 'Auto call queued. The customer is called in a moment.',
  'ac.queuedQuiet': 'Auto call queued. It is quiet hours, so the call goes out at {time}.',
  'ac.state.PENDING': 'Starting',
  'ac.state.CALL_QUEUED': 'Automatic call queued',
  'ac.state.CALLING': 'Calling the customer',
  'ac.state.NO_ANSWER': 'No answer yet',
  'ac.state.SMS_LINK_SENT': 'Confirm link sent by SMS',
  'ac.state.SELLER_REVIEW': 'Waiting for your review',
  'ac.state.CONFIRMED': 'Confirmed',
  'ac.state.CANCELLED': 'Cancelled',
  'ac.state.SUPERSEDED': 'Started again after an edit',
  'ac.reason.CUSTOMER_BLOCKED': 'Blocked customer — check before sending',
  'ac.reason.HIGH_RISK': 'High return risk',
  'ac.reason.HIGH_VALUE': 'High COD — call to confirm',
  'ac.reason.TRUSTED_REPEAT': 'Trusted repeat customer',
  'ac.reason.TRUSTED_NETWORK': 'Trusted across shops',
  'ac.reason.VERIFY_NEW': 'New customer — call to confirm',
  'ac.reason.SHOP_MANUAL': 'You confirm every order yourself',
  'ac.reason.CALL_EVERYONE': 'Your shop calls every customer',
  'ac.err.CONFIRMATION_CUSTOMER_BLOCKED': 'This customer is blocked; the shop does not call them.',
  'ac.err.CONFIRMATION_CALL_LIMIT': 'This customer already had today’s calls. Try tomorrow.',
  'ac.err.NO_VOICE_CREDIT': 'No calls left right now. The Workstation page shows what you have.',
  'ac.err.AUTO_CALLS_OFF': 'Automatic calls are off for this shop.',
  'ac.err.CONFIRMATION_NOT_IN_REVIEW': 'This order is no longer waiting for your review.',
  'ac.err.ORDER_NOT_DRAFT': 'This order is already confirmed or moved on.',
  'ac.err.CUSTOMER_PHONE_MISSING': 'This order has no customer number to call.',
} as const;

export const autoCallBn: Record<keyof typeof autoCallEn, string> = {
  'ac.title': 'কাস্টমারের কনফার্মেশন',
  'ac.why': 'কারণ',
  'ac.button': 'এখনই অটো কল',
  'ac.hint': 'অটো কলে কাস্টমারকে কনফার্ম করতে 1 আর বাতিল করতে 2 চাপতে বলা হয়।',
  'ac.queued': 'অটো কল তালিকায় আছে। একটু পরেই কাস্টমারকে কল যাবে।',
  'ac.queuedQuiet': 'অটো কল তালিকায় আছে। এখন কল না করার সময়, তাই কল যাবে {time}-এ।',
  'ac.state.PENDING': 'শুরু হচ্ছে',
  'ac.state.CALL_QUEUED': 'অটো কল অপেক্ষায়',
  'ac.state.CALLING': 'কাস্টমারকে কল করা হচ্ছে',
  'ac.state.NO_ANSWER': 'এখনও উত্তর নেই',
  'ac.state.SMS_LINK_SENT': 'SMS-এ কনফার্ম লিংক পাঠানো হয়েছে',
  'ac.state.SELLER_REVIEW': 'আপনার যাচাইয়ের অপেক্ষায়',
  'ac.state.CONFIRMED': 'কনফার্ম হয়েছে',
  'ac.state.CANCELLED': 'বাতিল',
  'ac.state.SUPERSEDED': 'এডিটের পর আবার শুরু হয়েছে',
  'ac.reason.CUSTOMER_BLOCKED': 'ব্লক করা কাস্টমার — পাঠানোর আগে দেখুন',
  'ac.reason.HIGH_RISK': 'রিটার্নের ঝুঁকি বেশি',
  'ac.reason.HIGH_VALUE': 'বেশি COD — কল করে কনফার্ম করুন',
  'ac.reason.TRUSTED_REPEAT': 'বিশ্বস্ত পুরনো কাস্টমার',
  'ac.reason.TRUSTED_NETWORK': 'অন্য দোকানেও বিশ্বস্ত',
  'ac.reason.VERIFY_NEW': 'নতুন কাস্টমার — কল করে কনফার্ম করুন',
  'ac.reason.SHOP_MANUAL': 'আপনি নিজে প্রতিটি অর্ডার কনফার্ম করেন',
  'ac.reason.CALL_EVERYONE': 'আপনার দোকান সব কাস্টমারকে কল করে',
  'ac.err.CONFIRMATION_CUSTOMER_BLOCKED': 'এই কাস্টমার ব্লক করা; দোকান তাকে কল করে না।',
  'ac.err.CONFIRMATION_CALL_LIMIT': 'এই কাস্টমারকে আজকের সব কল করা হয়ে গেছে। কাল আবার চেষ্টা করুন।',
  'ac.err.NO_VOICE_CREDIT': 'এখন আর কল বাকি নেই। ওয়ার্কস্টেশন পেজে হিসাব দেখুন।',
  'ac.err.AUTO_CALLS_OFF': 'এই দোকানে অটো কল বন্ধ আছে।',
  'ac.err.CONFIRMATION_NOT_IN_REVIEW': 'এই অর্ডারটি আর আপনার যাচাইয়ের অপেক্ষায় নেই।',
  'ac.err.ORDER_NOT_DRAFT': 'এই অর্ডারটি আগেই কনফার্ম হয়েছে বা এগিয়ে গেছে।',
  'ac.err.CUSTOMER_PHONE_MISSING': 'এই অর্ডারে কল করার মতো নম্বর নেই।',
};
