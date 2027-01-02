/**
 * When the money of a delivered order moves, said the same way everywhere (audit, phase 2).
 *
 * The days come from the API (`money.timeline` of `GET /v1/public/site-config`), which reads them
 * from the settings the ledger obeys. Without them a sentence stays true and names no number.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type stripping.
 */

export type TimelineLocale = 'en' | 'bn';

export interface Timeline {
  /** The usual return time after the delivery; an order may have a longer one. */
  hold_days: number;
  /** The day the weekly lists close, Monday is 0. */
  statement_weekday: number;
  statement_due_days: number;
  /** Days without an answer after which a sent payment counts as received; null = it waits. */
  confirm_days: number | null;
}

const day = (value: unknown): value is number => typeof value === 'number' && Number.isInteger(value) && value >= 0;

/** Whole or not at all: half a rule is no rule. */
export function parseTimeline(value: unknown): Timeline | null {
  if (!value || typeof value !== 'object') return null;
  const raw = value as Record<string, unknown>;
  if (!day(raw.hold_days) || !day(raw.statement_weekday) || raw.statement_weekday > 6 || !day(raw.statement_due_days)) return null;
  return { hold_days: raw.hold_days, statement_weekday: raw.statement_weekday, statement_due_days: raw.statement_due_days, confirm_days: day(raw.confirm_days) ? raw.confirm_days : null };
}

const WEEKDAYS = {
  en: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
  bn: ['সোমবার', 'মঙ্গলবার', 'বুধবার', 'বৃহস্পতিবার', 'শুক্রবার', 'শনিবার', 'রবিবার'],
} as const;

const days = (n: number, locale: TimelineLocale): string =>
  locale === 'bn' ? `${String(n).replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)]!)} দিন` : `${n} ${n === 1 ? 'day' : 'days'}`;

/** `{hold}`, `{day}`, `{due}` in a sentence: "10 days", "Friday", "7 days", else words without a number. */
export function timelineValues(timeline: Timeline | null | undefined, locale: TimelineLocale): Record<'hold' | 'day' | 'due', string> {
  const bn = locale === 'bn';
  if (!timeline) return { hold: bn ? 'কয়েক দিন' : 'a few days', day: bn ? 'সপ্তাহে' : 'week', due: bn ? 'কয়েক দিন' : 'a few days' };
  return { hold: days(timeline.hold_days, locale), day: WEEKDAYS[locale][timeline.statement_weekday]!, due: days(timeline.statement_due_days, locale) };
}

const copy = {
  en: {
    title: 'When the money moves',
    hint: 'A delivery does not pay the creator at once.',
    steps: {
      delivered: ['Delivered', 'The courier marks the parcel as delivered.'],
      hold: ['Return time', 'Usually {hold}, longer for some orders. If the parcel comes back, nobody pays.'],
      eligible: ['Commission counts', 'The return time is over, so the creator is owed the commission.'],
      list: ['Weekly list', 'Every {day} the shop gets one list of such orders.'],
      paid: ['The shop pays', 'It has {due} to send the money by bKash, Nagad or bank.'],
      confirmed: ['The creator confirms', 'The creator checks the money and says it arrived.'],
      balance: ['In the balance', 'The commission goes from the shop’s wallet to the creator’s ecomsbd balance by itself.'],
      withdraw: ['The creator withdraws', 'From the balance to bKash, Nagad or a bank.'],
    },
    silent: 'The creator checks the money and says it arrived. After {confirm} without an answer, a payment with a TrxID or a screenshot counts as received.',
  },
  bn: {
    title: 'টাকা কখন যায়',
    hint: 'ডেলিভারি হলেই ক্রিয়েটর সাথে সাথে টাকা পান না।',
    steps: {
      delivered: ['ডেলিভারি হলো', 'কুরিয়ার জানায়, পার্সেল পৌঁছেছে।'],
      hold: ['রিটার্নের সময়', 'সাধারণত {hold}, কিছু অর্ডারে বেশি। পার্সেল ফেরত এলে কাউকে টাকা দিতে হয় না।'],
      eligible: ['কমিশন পাওনা হলো', 'রিটার্নের সময় শেষ, এখন ক্রিয়েটর কমিশন পাবেন।'],
      list: ['সপ্তাহের তালিকা', 'প্রতি {day} দোকান এমন অর্ডারের একটা তালিকা পায়।'],
      paid: ['দোকান টাকা দেয়', 'বিকাশ, নগদ বা ব্যাংকে পাঠাতে দোকানের সময় {due}।'],
      confirmed: ['ক্রিয়েটর নিশ্চিত করেন', 'ক্রিয়েটর দেখে জানান যে টাকা এসেছে।'],
      balance: ['ব্যালেন্সে আসে', 'কমিশন দোকানের ওয়ালেট থেকে নিজেই ক্রিয়েটরের ecomsbd ব্যালেন্সে যায়।'],
      withdraw: ['ক্রিয়েটর তুলে নেন', 'ব্যালেন্স থেকে বিকাশ, নগদ বা ব্যাংকে।'],
    },
    silent: 'ক্রিয়েটর দেখে জানান যে টাকা এসেছে। {confirm} উত্তর না দিলে, TrxID বা স্ক্রিনশট থাকা পেমেন্ট পাওয়া হয়েছে ধরা হয়।',
  },
} as const;

export type TimelineStepKey = keyof (typeof copy)['en']['steps'];

const DIRECT: TimelineStepKey[] = ['delivered', 'hold', 'eligible', 'list', 'paid', 'confirmed'];
const ESCROW: TimelineStepKey[] = ['delivered', 'hold', 'eligible', 'balance', 'withdraw'];

/** The steps of one delivered order, in order. `escrow`: the money waits with us, not with the shop. */
export function moneyTimeline(timeline: Timeline | null | undefined, locale: TimelineLocale, escrow = false): { title: string; hint: string; steps: { key: TimelineStepKey; title: string; line: string }[] } {
  const c = copy[locale];
  const values: Record<string, string> = { ...timelineValues(timeline, locale), confirm: timeline?.confirm_days ? days(timeline.confirm_days, locale) : '' };
  const fill = (text: string) => text.replace(/\{(\w+)\}/g, (_all, key: string) => values[key] ?? '');
  const steps = (escrow ? ESCROW : DIRECT).map((key) => {
    const [title, line] = c.steps[key];
    return { key, title, line: fill(key === 'confirmed' && values.confirm ? c.silent : line) };
  });
  return { title: c.title, hint: c.hint, steps };
}
