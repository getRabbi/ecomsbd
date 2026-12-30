/**
 * The shop's balance and a plan that renews from it: types, copy and rules, for the web only.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type stripping. The
 * server holds the money, sets the price and decides; nothing here moves anything.
 */

import type { ReceivingAccount } from './manual-payment.ts';
import type { OnlineOffer } from './online-pay.ts';

export type BalanceLocale = 'en' | 'bn';
export type AutoPeriod = 'MONTHLY' | 'YEARLY';

/** `GET /v1/billing/balance`. */
export interface ShopBalance {
  /** Money may be added here now, and renewing turned on. What is there is shown anyway. */
  enabled: boolean;
  balance_paisa: number;
  min_top_up_paisa: number;
  max_top_up_paisa: number;
  room_paisa: number;
  auto_renew: boolean;
  auto_period: AutoPeriod | null;
  auto_price_paisa: number | null;
  next_renewal: { state: 'READY' | 'SHORT' | 'CONFIRM'; amount_paisa: number | null; short_paisa: number; months: number; at: string | null } | null;
  /** The plan that can renew from here; null on Free, in the trial and for a Google Play plan. */
  plan: { code: string; name_en: string; name_bn: string; price_monthly_paisa: number; price_yearly_paisa: number; ends_at: string } | null;
  online: OnlineOffer;
  accounts: ReceivingAccount[];
  entries: BalanceEntry[];
}

export interface BalanceEntry {
  id: string;
  kind: string;
  amount_paisa: number;
  balance_after_paisa: number;
  created_at: string;
}

/** A shop that has nothing to do with a balance sees no card at all. */
export const balanceShown = (view: ShopBalance | null | undefined): view is ShopBalance =>
  Boolean(view && (view.enabled || view.balance_paisa > 0 || view.auto_renew || view.entries.length));

/** Whole taka as typed, in either script; null when it is not a number. */
export function typedPaisa(raw: string): number | null {
  const text = raw.replace(/[০-৯]/g, (digit) => String('০১২৩৪৫৬৭৮৯'.indexOf(digit))).replace(/[\s,৳]/g, '');
  return /^[0-9]{1,7}$/.test(text) ? Number(text) * 100 : null;
}

/** The most that can be added at once now. */
export const mostPaisa = (view: Pick<ShopBalance, 'max_top_up_paisa' | 'room_paisa'>): number => Math.min(view.max_top_up_paisa, view.room_paisa);

export const canAdd = (view: ShopBalance): boolean =>
  view.enabled && mostPaisa(view) >= view.min_top_up_paisa && (view.online.available || view.accounts.length > 0);

export const amountOk = (view: ShopBalance, paisa: number | null): paisa is number => paisa !== null && paisa >= view.min_top_up_paisa && paisa <= mostPaisa(view);

/** Amounts to choose from: what the next renewal lacks first, then what a month and a year of the plan lack (or cost, once they are covered). */
export function quickAmounts(view: ShopBalance): number[] {
  const wholeTaka = (paisa: number) => Math.ceil(paisa / 100) * 100;
  const lacks = (price: number) => Math.max(view.min_top_up_paisa, wholeTaka(price > view.balance_paisa ? price - view.balance_paisa : price));
  const wanted = view.plan
    ? [view.next_renewal?.short_paisa ? lacks(view.balance_paisa + view.next_renewal.short_paisa) : 0, lacks(view.plan.price_monthly_paisa), lacks(view.plan.price_yearly_paisa)]
    : [50_000, 100_000, 200_000];
  return [...new Set(wanted)].filter((paisa) => amountOk(view, paisa)).slice(0, 3);
}

export const balanceCopy = {
  en: {
    title: 'Your balance',
    intro: 'Money you keep here can renew your plan by itself. What you do not use stays yours: write to support and we send it back.',
    now: 'In your balance',
    add: 'Add money',
    addTitle: 'How much do you want to add?',
    amount: 'Amount in taka',
    limits: 'From {least} to {most}, in whole taka.',
    full: 'Your balance is full for now.',
    closed: 'Adding money is not open right now.',
    item: 'Your shop’s balance',
    detail: 'Used only to pay ecomsbd',
    once: 'This goes into your balance. Nothing else is taken from your card or wallet later.',
    agree: 'I agree to the {terms}. This money is for paying ecomsbd, and what I do not use is sent back when I ask.',
    sendTo: 'Send {amount} to this number first',
    send: 'Submit the TrxID',
    sent: 'Received. A person checks the TrxID, then the money shows here.',
    waiting: 'Waiting for a check',
    autoTitle: 'Renew my plan by itself',
    autoNone: 'This works for a plan you paid for on this page. Choose a plan above first.',
    autoHow: 'For how long each time?',
    month: '1 month, {price}',
    year: '12 months, {price}',
    autoYes: 'On {date} we take {price} from your balance and {name} goes on. The same again at the end of every {length}, until you turn it off. We tell you 3 days before.',
    lengthMonth: 'month',
    lengthYear: 'year',
    autoOn: 'Yes, renew by itself',
    autoOff: 'Turn off',
    offDone: 'Turned off. Your money stays in your balance.',
    ready: 'On. {price} is taken on {date} and {name} goes on.',
    short: 'On. {name} needs {price} on {date}, and {short} of it is still missing. Add it before then.',
    confirm: 'Nothing will be taken: your plan or its price has changed since you turned this on. Choose again below.',
    paused: 'On, but this plan cannot renew from the balance now, so nothing is taken.',
    priceChanged: 'The price has just changed. Look at the new one and press again.',
    history: 'What went in and out',
    after: 'Balance {amount}',
    kinds: {
      TOP_UP: 'Money added',
      RENEWAL: 'Plan renewed',
      PAID_BACK: 'Sent back to you',
      CORRECTION: 'Corrected by our team',
      TOP_UP_REFUNDED: 'Payment refunded',
    } as Record<string, string>,
    other: 'Change',
  },
  bn: {
    title: 'আপনার ব্যালেন্স',
    intro: 'এখানে টাকা রাখলে আপনার প্ল্যান নিজে থেকেই নবায়ন হতে পারে। যেটুকু খরচ হবে না, তা আপনারই: সাপোর্টে লিখলে আমরা ফেরত পাঠাই।',
    now: 'ব্যালেন্সে আছে',
    add: 'টাকা যোগ করুন',
    addTitle: 'কত টাকা যোগ করবেন?',
    amount: 'কত টাকা',
    limits: '{least} থেকে {most}, পুরো টাকায়।',
    full: 'আপনার ব্যালেন্স আপাতত ভরা।',
    closed: 'এখন টাকা যোগ করা যাচ্ছে না।',
    item: 'আপনার শপের ব্যালেন্স',
    detail: 'শুধু ecomsbd-এর পেমেন্টে খরচ হয়',
    once: 'টাকাটা আপনার ব্যালেন্সে জমা হবে। পরে আপনার কার্ড বা ওয়ালেট থেকে আর কিছু কাটা হবে না।',
    agree: 'আমি {terms} মানছি। এই টাকা ecomsbd-কে পেমেন্ট করার জন্য, আর যা খরচ হবে না, চাইলে তা ফেরত পাব।',
    sendTo: 'আগে এই নম্বরে {amount} পাঠান',
    send: 'TrxID জমা দিন',
    sent: 'পেয়েছি। আমাদের একজন TrxID মিলিয়ে দেখলে টাকা এখানে দেখা যাবে।',
    waiting: 'যাচাইয়ের অপেক্ষায়',
    autoTitle: 'প্ল্যান নিজে থেকে নবায়ন',
    autoNone: 'এই পেজে পেমেন্ট করা প্ল্যানের জন্য এটি কাজ করে। আগে উপরে একটি প্ল্যান নিন।',
    autoHow: 'প্রতিবার কত দিনের জন্য?',
    month: '১ মাস, {price}',
    year: '১২ মাস, {price}',
    autoYes: '{date} তারিখে আপনার ব্যালেন্স থেকে {price} নেওয়া হবে, আর {name} প্ল্যান চলতে থাকবে। বন্ধ না করা পর্যন্ত প্রতি {length} শেষে একইভাবে হবে। ৩ দিন আগে আমরা জানাব।',
    lengthMonth: 'মাস',
    lengthYear: 'বছর',
    autoOn: 'হ্যাঁ, নিজে থেকে নবায়ন হোক',
    autoOff: 'বন্ধ করুন',
    offDone: 'বন্ধ হয়েছে। টাকা আপনার ব্যালেন্সেই আছে।',
    ready: 'চালু আছে। {date} তারিখে {price} নেওয়া হবে, আর {name} প্ল্যান চলতে থাকবে।',
    short: 'চালু আছে। {date} তারিখে {name} প্ল্যানের জন্য {price} লাগবে, এখনো {short} কম আছে। তার আগে যোগ করুন।',
    confirm: 'কোনো টাকা নেওয়া হবে না: এটি চালু করার পর আপনার প্ল্যান বা তার দাম বদলেছে। নিচে আবার বেছে নিন।',
    paused: 'চালু আছে, কিন্তু এই প্ল্যান এখন ব্যালেন্স থেকে নবায়ন করা যায় না, তাই কোনো টাকা নেওয়া হবে না।',
    priceChanged: 'দাম এইমাত্র বদলেছে। নতুন দাম দেখে আবার চাপুন।',
    history: 'জমা আর খরচ',
    after: 'ব্যালেন্স {amount}',
    kinds: {
      TOP_UP: 'টাকা যোগ হয়েছে',
      RENEWAL: 'প্ল্যান নবায়ন',
      PAID_BACK: 'আপনাকে ফেরত পাঠানো হয়েছে',
      CORRECTION: 'আমাদের টিম ঠিক করেছে',
      TOP_UP_REFUNDED: 'পেমেন্ট ফেরত গেছে',
    } as Record<string, string>,
    other: 'পরিবর্তন',
  },
} as const;

/** What a movement was. A kind this file does not know is only called a change. */
export const entryName = (entry: Pick<BalanceEntry, 'kind'>, locale: BalanceLocale): string => balanceCopy[locale].kinds[entry.kind] ?? balanceCopy[locale].other;

/** Which sentence says how the next renewal stands; null while it is off. */
export function renewalSays(view: ShopBalance): 'ready' | 'short' | 'confirm' | 'paused' | null {
  if (!view.auto_renew) return null;
  if (!view.next_renewal) return 'paused';
  return ({ READY: 'ready', SHORT: 'short', CONFIRM: 'confirm' } as const)[view.next_renewal.state];
}

/** Missing money is an alarm only in the last days, when the shop is written to as well. */
const URGENT_MS = 3 * 86_400_000;
export function renewalWarns(view: ShopBalance, now: Date): boolean {
  const says = renewalSays(view);
  const at = view.next_renewal?.at;
  return says === 'confirm' || says === 'paused' || (says === 'short' && (!at || new Date(at).getTime() - now.getTime() <= URGENT_MS));
}

/** The plans card may only promise a renewal that will really be tried. */
export function renewsByItself(view: ShopBalance | null | undefined): boolean {
  const says = view ? renewalSays(view) : null;
  return says === 'ready' || says === 'short';
}
