/**
 * Plans, Free's fee and SMS / call credit as the seller sees them (PLANS_PROMPT.md Q3).
 *
 * Every number comes from the API: the plans and their prices from the Pricing Book (site
 * config or `GET /v1/billing/plan-options`), what is left from `GET /v1/billing/credits`. The
 * math here only compares those numbers; it never invents one.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type stripping.
 */

import type { OnlineOffer } from './online-pay.ts';

export type PlanLocale = 'en' | 'bn';
export type PlanCode = 'free' | 'starter' | 'pro';

/** One plan of the Pricing Book (`PlanTerms`). */
export interface Plan {
  code: PlanCode;
  name_en: string;
  name_bn: string;
  price_monthly_paisa: number;
  price_yearly_paisa: number;
  seller_fee_bps: number;
  sms_segments: number;
  auto_calls: number;
  ai_parse_monthly: number;
  ai_helpers_monthly: number;
  priority_support: boolean;
  trial_days: number;
  on_sale: boolean;
}

/** The version that waits for its day: the "From {date}" banner. */
export interface PlanNext {
  effective_from: string;
  seller_fee_bps: number;
  plans: Plan[];
}

/** `GET /v1/billing/plan-options`. */
export interface PlanOptions {
  plans: Plan[];
  current: {
    plan: PlanCode;
    status: string;
    source?: string;
    trial?: boolean;
    period_end?: string | null;
    grace_until?: string | null;
    cancel_at_period_end?: boolean;
    /** The days left, as days on each paid plan; missing from an older API. */
    left_days?: Partial<Record<PlanCode, number>>;
  };
  trial: { available: boolean; reason: 'NO_TRIAL' | 'ON_PLAN' | 'USED' | 'PHONE' | null; plan: PlanCode; days: number };
  /** TRX_ID on the web; PLAY in the Play build when Play works; WEB_ONLY = "Subscribe on web" (no link). */
  pay_with: 'TRX_ID' | 'PLAY' | 'WEB_ONLY';
  /** By sending the money and typing the TrxID. */
  available: boolean;
  /** Paying on the hosted page (web only); missing from an older API. */
  online?: OnlineOffer;
  unavailable_reason: string | null;
  accounts: { method: 'BKASH' | 'NAGAD'; number: string; label: string }[];
  deal_value_30d_paisa: number;
  /** What runs for this shop today; missing (an older API) says nothing against it. */
  features?: { auto_calls: boolean; ai_parse: boolean };
  next: PlanNext | null;
}

export type CreditSource = 'plan' | 'ad_bonus' | 'grants' | 'bought';

/** One row of `GET /v1/billing/credits`. */
export interface CreditBalance {
  kind: 'SMS' | 'CALLS';
  metered: boolean;
  sources: { plan: { included: number | null; used: number; left: number | null }; ad_bonus: number; grants: number; bought: number };
  total_left: number | null;
  total_month: number | null;
  per_day: number;
  days_left: number | null;
}

export interface Credits {
  low_balance_pct: number;
  credits: CreditBalance[];
}

/** ৳10,000: the calculator's start when a shop has no deal in 30 days (decision Q-D3). */
export const CALC_DEFAULT_PAISA = 1_000_000;

/** `amount × bps / 10000`, half up: the API's rounding. */
const feeOf = (paisa: number, bps: number): number => Math.floor((paisa * bps + 5000) / 10_000);

/** The plans a shop can be on or choose: Free and every plan on sale, cheapest first. */
export function choosable(plans: Plan[]): Plan[] {
  return plans.filter((plan) => plan.code === 'free' || plan.on_sale).sort((a, b) => a.price_monthly_paisa - b.price_monthly_paisa);
}

/** A month on this plan for a seller with `dealsPaisa` of creator deals: price + fee. */
export const planMonth = (plan: Plan, dealsPaisa: number): number => plan.price_monthly_paisa + feeOf(dealsPaisa, plan.seller_fee_bps);

/** The plan with the lowest month; on a tie the cheaper one (never an upsell). */
export function bestPlan(plans: Plan[], dealsPaisa: number): Plan | null {
  let best: Plan | null = null;
  for (const plan of choosable(plans)) {
    if (!best || planMonth(plan, dealsPaisa) < planMonth(best, dealsPaisa)) best = plan;
  }
  return best;
}

/** From which monthly deal value (paisa, rounded up) `dearer` costs less than `cheaper`. */
/** D19: the cheapest plan at this monthly sum, and why: what it saves against Free, and where the
 *  next dearer plan starts to cost less. */
export function planAdvice(plans: Plan[], dealsPaisa: number): { best: Plan; saves: { paisa: number; than: Plan } | null; next: { plan: Plan; from: number } | null } | null {
  const list = choosable(plans);
  const best = bestPlan(list, dealsPaisa);
  if (!best) return null;
  const free = list[0]!;
  const saved = planMonth(free, dealsPaisa) - planMonth(best, dealsPaisa);
  const dearer = list[list.indexOf(best) + 1];
  const from = dearer ? breakEven(best, dearer) : null;
  return {
    best,
    saves: saved > 0 ? { paisa: saved, than: free } : null,
    // In whole taka, rounded up: at that sum it is cheaper, never a taka early.
    next: dearer && from !== null ? { plan: dearer, from: Math.ceil(from / 100) * 100 } : null,
  };
}

export function breakEven(cheaper: Plan, dearer: Plan): number | null {
  const saved = cheaper.seller_fee_bps - dearer.seller_fee_bps;
  if (saved <= 0) return null;
  return Math.ceil(((dearer.price_monthly_paisa - cheaper.price_monthly_paisa) * 10_000) / saved);
}

/**
 * The save line under a deal's fee: the first plan above the shop's that charges less on THIS
 * deal than it pays now (`paidPaisa`, after any offer). `null` when no plan saves anything (the
 * line is then not shown).
 */
export function planSaving(
  plans: Plan[],
  current: PlanCode,
  dealPaisa: number,
  paidPaisa?: number,
): { plan: Plan; feePaisa: number; savePaisa: number } | null {
  const list = choosable(plans);
  const mine = list.find((plan) => plan.code === current) ?? list[0];
  if (!mine || dealPaisa <= 0) return null;
  const now = paidPaisa ?? feeOf(dealPaisa, mine.seller_fee_bps);
  for (const plan of list) {
    if (plan.price_monthly_paisa <= mine.price_monthly_paisa || plan.seller_fee_bps >= mine.seller_fee_bps) continue;
    const feePaisa = feeOf(dealPaisa, plan.seller_fee_bps);
    if (now - feePaisa > 0) return { plan, feePaisa, savePaisa: now - feePaisa };
  }
  return null;
}

/**
 * "From {date} the Free fee is 15 % — Growth keeps it at 7 %": only before that day, only when
 * Free's fee goes up, and only while a cheaper-fee plan is on sale in the new version.
 */
export function feeChange(next: PlanNext | null | undefined, nowFreeBps: number, now: Date): { date: string; freeBps: number; plan: Plan } | null {
  if (!next || new Date(next.effective_from).getTime() <= now.getTime()) return null;
  const free = next.plans.find((plan) => plan.code === 'free');
  const freeBps = free?.seller_fee_bps ?? next.seller_fee_bps;
  if (freeBps <= nowFreeBps) return null;
  const plan = choosable(next.plans).find((item) => item.code !== 'free' && item.seller_fee_bps < freeBps);
  return plan ? { date: next.effective_from, freeBps, plan } : null;
}

/** The bars of one credit row: each source's share of what is left this month. */
export function creditBars(row: CreditBalance): { source: CreditSource; units: number; pct: number }[] {
  const parts: [CreditSource, number][] = [
    ['plan', row.sources.plan.left ?? 0],
    ['ad_bonus', row.sources.ad_bonus],
    ['grants', row.sources.grants],
    ['bought', row.sources.bought],
  ];
  const all = Math.max(1, row.total_month ?? parts.reduce((sum, [, units]) => sum + units, 0));
  return parts.filter(([, units]) => units > 0).map(([source, units]) => ({ source, units, pct: Math.min(100, Math.round((100 * units) / all)) }));
}

/** Low when what is left falls to the book's share of the month; empty at 0. */
export function creditLevel(row: CreditBalance, lowPct: number): 'ok' | 'low' | 'empty' | 'free' {
  if (!row.metered || row.total_left === null) return 'free';
  if (row.total_left <= 0) return 'empty';
  if (row.total_month && row.total_left * 100 <= lowPct * row.total_month) return 'low';
  return 'ok';
}

const DAY = 86_400_000;
/** A paid month is 30 days, as in the API. */
const DAYS_PER_MONTH = 30;

/**
 * What a payment does to the time a shop has, said before the money: the sentence (`say` is its
 * name in the copy), the days left, what they become on another plan by price, and where the
 * paid time then ends. `null` on Free, where a payment only starts a plan, and for a change of
 * plan with nothing left or an API that does not say.
 */
export function paidTime(
  current: PlanOptions['current'],
  to: PlanCode,
  months: number,
  now: Date,
): { say: 'renewDays' | 'renewNow' | 'changeDays' | 'trialPaid'; left: number; days: number; end: string } | null {
  if (current.plan === 'free') return null;
  const from = now.getTime();
  const till = (start: number) => new Date(start + DAYS_PER_MONTH * months * DAY).toISOString();
  if (current.trial) return { say: 'trialPaid', left: 0, days: 0, end: till(from) };
  if (current.plan === to) {
    const start = Math.max(from, current.period_end ? new Date(current.period_end).getTime() : 0);
    const left = Math.ceil((start - from) / DAY);
    return { say: left > 0 ? 'renewDays' : 'renewNow', left, days: left, end: till(start) };
  }
  const left = current.left_days?.[current.plan] ?? 0;
  const days = current.left_days?.[to];
  if (left <= 0 || days === undefined) return null;
  return { say: 'changeDays', left, days, end: till(from + days * DAY) };
}

export const planName = (plan: Pick<Plan, 'name_en' | 'name_bn'>, locale: PlanLocale): string => (locale === 'bn' ? plan.name_bn : plan.name_en);

/** Where every "Top up" goes: the pack list on the workstation page. */
export const PLAN_PAGE = '/creators/plan';
export const TOP_UP_HREF = '/creators/plan#top-up';
export const PLANS_HREF = '/creators/plan#plans';

export const plansCopy = {
  en: {
    plansTitle: 'Plans',
    plansIntro: 'The workstation is free for everyone. Plans only lower your ad fee and add SMS and calls.',
    current: 'Your plan',
    monthly: 'Monthly',
    yearly: 'Yearly',
    perMonth: '{price} a month',
    perYear: '{price} a year',
    freePrice: 'Free',
    fee: '{rate} fee on creator deals',
    sms: '{n} SMS a month',
    calls: '{n} automatic calls a month',
    ai: '{n} AI order readings a month',
    soon: 'Soon',
    callsSoon: 'Automatic calls are not open for your shop yet.',
    aiSoon: 'AI order reading is not open for your shop yet.',
    priority: 'Priority support',
    upgrade: 'Upgrade',
    payOff: "Payments open soon — we're adding our bKash/Nagad number",
    change: 'Change to this',
    renew: 'Renew',
    keepTrial: 'Pay to keep it',
    yours: 'Your plan',
    ends: 'Paid to {date}',
    trialEnds: 'Free trial to {date}',
    grace: 'Pay by {date} to keep it',
    noRenew: 'A web plan does not renew by itself: nothing to cancel. It ends on {date}, then you are on Free.',
    trial: 'Try {name} free for {days} days',
    trialPhone: 'Verify your phone to start the free trial (once per person).',
    trialUsed: 'The free trial was already used.',
    trialStarted: 'Your free trial has started.',
    webOnly: 'Subscribe on web',
    webOnlyHint: 'Plans are not sold in this app yet. Open ecomsbd.com on a computer or phone browser.',
    payTitle: 'Pay for {name}, {period}',
    changeDays: 'You have {left} days of {from} left. By price they become {days} days of {name}. With this payment you are paid to about {date}.',
    renewDays: 'You have {left} days of {name} left, and they all stay. With this payment you are paid to {date}.',
    renewNow: 'With this payment your {name} plan is paid to about {date}.',
    trialPaid: 'The free trial ends when your payment is confirmed, and your paid time starts then: to about {date}.',
    sendTo: 'Send {amount} to',
    paid: 'Thank you. We check the TrxID, then your plan starts.',
    calcTitle: 'Which plan is cheapest for you?',
    calcLabel: 'Creator deals a month (৳)',
    calcExample: 'An example: you have no deal in the last 30 days.',
    calcSample: 'An example: ৳10,000 of creator deals in a month.',
    calcYours: 'Your last 30 days.',
    calcBest: 'Cheapest',
    calcMonth: '{price} + {fee} fee = {total} a month',
    breakEven: '{name} pays for itself from {amount} of deals a month.',
    creditTitle: 'SMS and calls left',
    source: { plan: 'Plan', ad_bonus: 'Ad bonus', grants: 'Given', bought: 'Bought' } as Record<CreditSource, string>,
    left: '{n} left',
    daysLeft: 'about {n} days left',
    unlimited: 'Not counted now',
    low: 'Running low',
    empty: 'None left',
    topUp: 'Top up',
    saveLine: 'On {name} this deal’s fee would be {fee} (save {save}).',
    banner: 'From {date} the Free fee is {free} — {name} keeps it at {rate}.',
    campaignOut: 'Out of SMS — top up to continue',
  },
  bn: {
    plansTitle: 'প্ল্যান',
    plansIntro: 'ওয়ার্কস্টেশন সবার জন্য ফ্রি। প্ল্যান শুধু আপনার বিজ্ঞাপন ফি কমায় আর এসএমএস ও কল যোগ করে।',
    current: 'আপনার প্ল্যান',
    monthly: 'মাসিক',
    yearly: 'বাৎসরিক',
    perMonth: 'মাসে {price}',
    perYear: 'বছরে {price}',
    freePrice: 'ফ্রি',
    fee: 'ক্রিয়েটর ডিলে {rate} ফি',
    sms: 'মাসে {n}টি এসএমএস',
    calls: 'মাসে {n}টি অটোমেটিক কল',
    ai: 'মাসে {n}টি এআই অর্ডার পড়া',
    soon: 'শিগগির',
    callsSoon: 'অটোমেটিক কল আপনার শপে এখনো চালু হয়নি।',
    aiSoon: 'এআই অর্ডার পড়া আপনার শপে এখনো চালু হয়নি।',
    priority: 'অগ্রাধিকার সাপোর্ট',
    upgrade: 'আপগ্রেড',
    payOff: 'পেমেন্ট শিগগির চালু হবে — আমরা আমাদের বিকাশ/নগদ নম্বর যোগ করছি',
    change: 'এটিতে বদলান',
    renew: 'নবায়ন করুন',
    keepTrial: 'পেমেন্ট করে চালু রাখুন',
    yours: 'আপনার প্ল্যান',
    ends: '{date} পর্যন্ত পরিশোধিত',
    trialEnds: '{date} পর্যন্ত ফ্রি ট্রায়াল',
    grace: 'রাখতে {date}-এর মধ্যে পরিশোধ করুন',
    noRenew: 'ওয়েবের প্ল্যান নিজে থেকে নবায়ন হয় না: বাতিলের কিছু নেই। {date}-এ শেষ হবে, তারপর আপনি ফ্রি-তে থাকবেন।',
    trial: '{days} দিন ফ্রি-তে {name} ব্যবহার করুন',
    trialPhone: 'ফ্রি ট্রায়াল শুরু করতে ফোন যাচাই করুন (প্রতি জনে একবার)।',
    trialUsed: 'ফ্রি ট্রায়াল আগেই ব্যবহার করা হয়েছে।',
    trialStarted: 'আপনার ফ্রি ট্রায়াল শুরু হয়েছে।',
    webOnly: 'ওয়েবে সাবস্ক্রাইব করুন',
    webOnlyHint: 'এই অ্যাপে এখনো প্ল্যান বিক্রি হয় না। কম্পিউটার বা ফোনের ব্রাউজারে ecomsbd.com খুলুন।',
    payTitle: '{name}-এর জন্য পরিশোধ, {period}',
    changeDays: 'আপনার {from} প্ল্যানের {left} দিন বাকি আছে। দামের হিসাবে তা {name} প্ল্যানের {days} দিন হবে। এই পেমেন্টের পর মেয়াদ থাকবে প্রায় {date} পর্যন্ত।',
    renewDays: 'আপনার {name} প্ল্যানের {left} দিন বাকি আছে, সবগুলোই থাকবে। এই পেমেন্টের পর মেয়াদ থাকবে {date} পর্যন্ত।',
    renewNow: 'এই পেমেন্টের পর আপনার {name} প্ল্যানের মেয়াদ থাকবে প্রায় {date} পর্যন্ত।',
    trialPaid: 'পেমেন্ট নিশ্চিত হলে ফ্রি ট্রায়াল শেষ হবে, আর তখন থেকেই পেমেন্টের মেয়াদ শুরু: প্রায় {date} পর্যন্ত।',
    sendTo: '{amount} পাঠান এই নম্বরে',
    paid: 'ধন্যবাদ। আমরা TrxID যাচাই করব, তারপর আপনার প্ল্যান শুরু হবে।',
    calcTitle: 'আপনার জন্য কোন প্ল্যান সবচেয়ে সস্তা?',
    calcLabel: 'মাসে ক্রিয়েটর ডিল (৳)',
    calcExample: 'একটি উদাহরণ: গত ৩০ দিনে আপনার কোনো ডিল নেই।',
    calcSample: 'একটি উদাহরণ: মাসে ৳১০,০০০-এর ক্রিয়েটর ডিল।',
    calcYours: 'আপনার গত ৩০ দিন।',
    calcBest: 'সবচেয়ে সস্তা',
    calcMonth: '{price} + {fee} ফি = মাসে {total}',
    breakEven: 'মাসে {amount} ডিল থেকে {name} নিজের খরচ তুলে নেয়।',
    creditTitle: 'এসএমএস ও কল বাকি',
    source: { plan: 'প্ল্যান', ad_bonus: 'বিজ্ঞাপন বোনাস', grants: 'দেওয়া', bought: 'কেনা' } as Record<CreditSource, string>,
    left: '{n}টি বাকি',
    daysLeft: 'প্রায় {n} দিন চলবে',
    unlimited: 'এখন গোনা হয় না',
    low: 'কমে আসছে',
    empty: 'শেষ',
    topUp: 'টপ আপ',
    saveLine: '{name}-এ এই ডিলের ফি হতো {fee} ({save} সাশ্রয়)।',
    banner: '{date} থেকে ফ্রি প্ল্যানের ফি {free} — {name}-এ থাকে {rate}।',
    campaignOut: 'এসএমএস শেষ — চালিয়ে যেতে টপ আপ করুন',
  },
};

export type PlansCopy = (typeof plansCopy)[PlanLocale];
