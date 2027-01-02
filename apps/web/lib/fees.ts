/**
 * Fees program P6: the fee of a creator deal, offers, codes and SMS / call credit, as the
 * seller sees them. The API does the math (`GET /v1/promotions/quote`); `feeSum` repeats it
 * only for the public calculator, which has no shop.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type stripping.
 */

import type { OnlineOffer } from './online-pay.ts';

export type FeeLocale = 'en' | 'bn';

export interface Offer {
  id: string;
  type: string;
  name_en: string;
  name_bn: string;
  rule_en: string;
  rule_bn: string;
  ends_at: string;
}

/** What a deal costs the seller. `discountPaisa` is already off `feePaisa`. */
export interface FeeView {
  creatorPaisa: number;
  grossPaisa: number;
  discountPaisa: number;
  feePaisa: number;
  totalPaisa: number;
  feeBps?: number | null;
  offer?: Pick<Offer, 'name_en' | 'name_bn'> | null;
}

/** `GET /v1/promotions/quote`. */
export interface DealQuote {
  creator_paisa: number;
  fee_gross_paisa: number;
  discount_paisa: number;
  fee_paisa: number;
  seller_total_paisa: number;
  seller_fee_bps: number;
  promotion: (Offer & { up_to_paisa: number }) | null;
  locked: Offer | null;
}

export interface MyOffer extends Offer {
  from: 'OFFER' | 'CODE' | 'REWARD';
  use_at: 'DEAL' | 'WORKSTATION' | 'PACK';
  needs_phone: boolean;
  uses_left: number;
  cap_paisa: number | null;
  left_paisa: number | null;
}

/** `GET /v1/promotions/mine`. `held`: the deals whose discount an admin still checks. */
export interface MyOffers {
  items: MyOffer[];
  used: Offer[];
  held: string[];
  saved_paisa: number;
  phone: { available: boolean; verified: boolean; last2: string | null };
}

export interface CodeAnswer {
  valid: boolean;
  result: string;
  message_en: string;
  message_bn: string;
  saved_paisa: number | null;
  sms: number;
  calls: number;
}

export interface CodeContext {
  place: 'DEAL' | 'WORKSTATION' | 'PACK';
  deal_type?: 'COMMISSION' | 'SPONSOR' | 'HIRE';
  amount_paisa?: number;
  pack_code?: string;
}

/** `GET /v1/billing/packs`. */
export interface Pack {
  code: string;
  kind: 'SMS' | 'CALLS';
  name_en: string;
  name_bn: string;
  units: number;
  price: { amount_paisa: number };
  discount_paisa: number;
  /** The shop turned automatic calls off itself: calls it buys wait until they are on. */
  switched_off?: boolean;
  /** Only in `not_usable`. */
  unavailable_reason?: string | null;
}

export interface Credit {
  kind: 'SMS' | 'CALLS';
  metered: boolean;
  included: number | null;
  used: number;
  remaining: number | null;
  extra_remaining: number;
  packs: { source: string; units: number; remaining: number; expires_at: string }[];
}

export interface Packs {
  available: boolean;
  unavailable_reason: string | null;
  /** SMS and calls are free until this day; a pack bought before it lasts from it. */
  free_until?: string | null;
  /** Paying on the hosted page (web only); missing from an older API. */
  online?: OnlineOffer;
  pay_with: 'TRX_ID' | 'PLAY';
  accounts: { method: 'BKASH' | 'NAGAD'; number: string; label: string }[];
  /** What this shop can buy. */
  packs: Pack[];
  /** Packs of a service that does not run for this shop: shown with the reason, never sold. */
  not_usable?: Pack[];
  credit: Credit[];
}

/** Why each kind of pack is not sold to this shop, one line per kind, in `feesCopy`'s keys. */
export function notUsableKeys(packs: Packs): ('noCalls' | 'noSms')[] {
  const keys = (packs.not_usable ?? []).map((pack) => (pack.kind === 'CALLS' ? 'noCalls' : 'noSms') as 'noCalls' | 'noSms');
  return [...new Set(keys)];
}

/** `amount × bps / 10000`, half up: the API's own rounding. */
export const feeOf = (paisa: number, bps: number): number => Math.floor((paisa * bps + 5000) / 10_000);

/** The whole sum of one deal; an offer sets the fee to `toBps`, at most `capPaisa` off. */
export function feeSum(creatorPaisa: number, bps: number, offer?: { toBps: number; capPaisa: number }): FeeView {
  const gross = feeOf(creatorPaisa, bps);
  const off = offer ? Math.max(0, Math.min(gross - feeOf(creatorPaisa, offer.toBps), offer.capPaisa)) : 0;
  return { creatorPaisa, grossPaisa: gross, discountPaisa: off, feePaisa: gross - off, totalPaisa: creatorPaisa + gross - off, feeBps: bps };
}

export function viewOfQuote(quote: DealQuote): FeeView {
  return {
    creatorPaisa: quote.creator_paisa,
    grossPaisa: quote.fee_gross_paisa,
    discountPaisa: quote.discount_paisa,
    feePaisa: quote.fee_paisa,
    totalPaisa: quote.seller_total_paisa,
    feeBps: quote.seller_fee_bps,
    offer: quote.promotion,
  };
}

/** A deal already made: the fee it stores has its discount taken off. */
export function viewOfDeal(creatorPaisa: number, feePaisa: number, discountPaisa = 0, offer?: Offer | null): FeeView {
  return {
    creatorPaisa,
    grossPaisa: feePaisa + discountPaisa,
    discountPaisa,
    feePaisa,
    totalPaisa: creatorPaisa + feePaisa,
    offer,
  };
}

export function localDigits(text: string, locale: FeeLocale): string {
  return locale === 'bn' ? text.replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)] ?? d) : text;
}

export const count = (value: number, locale: FeeLocale): string => localDigits(value.toLocaleString('en-US'), locale);

/** `৳2,000` / `৳২,০০০`; paisa only when there are some. */
export function taka(paisa: number, locale: FeeLocale): string {
  const text = (Math.abs(paisa) / 100).toLocaleString('en-US', {
    minimumFractionDigits: paisa % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  });
  return localDigits(`${paisa < 0 ? '−' : ''}৳${text}`, locale);
}

export const pct = (bps: number, locale: FeeLocale): string => localDigits(`${bps / 100}%`, locale);

export const offerName = (offer: Pick<Offer, 'name_en' | 'name_bn'>, locale: FeeLocale): string =>
  locale === 'bn' ? offer.name_bn : offer.name_en;
export const offerRule = (offer: Offer, locale: FeeLocale): string => (locale === 'bn' ? offer.rule_bn : offer.rule_en);

export function fillFee(text: string, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (_all, key: string) => values[key] ?? '');
}

export const feesCopy = {
  en: {
    creatorGets: 'Creator gets',
    fee: 'ecomsbd fee',
    feeRate: 'ecomsbd fee {rate}',
    vat: 'VAT included',
    offer: 'Offer',
    youPay: 'You pay',
    creatorsFree: 'Creators pay nothing.',
    /** The three sentences with `Payout` replace the ones above once a withdrawal has a fee. */
    creatorsFreePayout: 'Creators pay no fee on what you pay them. ecomsbd keeps {payout} when they withdraw their ecomsbd balance.',
    perOrder: 'For each delivered order',
    upTo: '{name}: saves up to {amount} here.',
    review: 'Discount under review. You will get it back if all is fine.',
    haveCode: 'Have a code?',
    codeLabel: 'Code',
    check: 'Check',
    use: 'Use this code',
    saved: 'Code saved. It is used on your next product or job.',
    savedPack: 'Code saved. It is used on your next pack.',
    applied: 'Done. The credit is in your account.',
    verifyTitle: 'Verify your phone to unlock: {name}',
    verifyWhy: 'This offer is one per person. We text you a code. We do not keep your number.',
    phone: 'Mobile number',
    sendCode: 'Text me a code',
    smsCode: 'Code from the text',
    verify: 'Verify',
    verifyPhone: 'Verify phone',
    phoneDone: 'Phone verified (ends in {last2}).',
    until: 'until {date}',
    title: 'Your free workstation',
    subtitle: 'Everything here is free. You pay only when you work with a creator.',
    included: 'Free, without a limit',
    includedList: [
      'Orders, customers and products',
      'All your courier accounts',
      'Team members',
      'Profit, reports and exports',
      'Buying, stock and forecasts',
      'WhatsApp messages from your own number',
    ],
    feeLine: 'Our only fee is {rate} on top of what a creator earns, VAT included. Creators pay nothing.',
    feeLinePayout: 'Our fee is {rate} on top of what a creator earns, VAT included. Creators pay no fee on what you pay them. ecomsbd keeps {payout} when they withdraw their ecomsbd balance.',
    sms: 'SMS',
    calls: 'Calls',
    creditTitle: 'SMS and calls this month',
    freeNow: 'SMS and calls are free now. Only a daily safety limit applies.',
    later: 'If that changes, we tell you {days} days before. Every month would then start with {sms} free SMS and {calls} free calls, work with creators would add more, and packs would be sold here.',
    used: 'used this month',
    leftOf: '{left} of {all} free left',
    extra: '{n} extra',
    source: {
      AD_BONUS: 'Bonus from your work with creators',
      PROMO: 'From an offer or code',
      PAYMENT_SUBMISSION: 'Pack you bought',
      PLAY: 'Pack you bought',
      ADMIN_GRANT: 'From ecomsbd',
    } as Record<string, string>,
    expires: '{left} of {all} left, until {date}',
    bonusTitle: 'Working with creators gives you more',
    bonus: 'Every {amount} you pay creators in a month gives {sms} SMS and {calls} calls the next month, up to {smsCap} SMS and {callsCap} calls.',
    packsTitle: 'Buy more SMS or calls',
    packsIntro: 'A pack lasts 90 days and is not refunded, even if some of it is left unused.',
    packsSend: 'Send the money first, then write the TrxID here. We check it, usually within a day.',
    packsOff: 'Packs are not on sale right now.',
    noCalls: 'Automatic calls cannot run for your shop yet, so call packs are not sold.',
    noSms: 'SMS cannot be sent right now, so SMS packs are not sold.',
    callsOff: 'Automatic calls are off in your settings. Calls you buy wait until you turn them on, and the days of the pack run meanwhile.',
    packsNoNumber: "Payments open soon — we're adding our bKash/Nagad number.",
    packsFree: 'SMS and calls are free now, so there is nothing to buy.',
    packsAhead: 'Free until {date} — you can buy ahead. The 90 days of a pack you buy now start that day.',
    choose: 'Choose a pack',
    sendTo: 'Send {amount} to',
    pay: 'Send the TrxID',
    paid: 'Sent. We check the TrxID and tell you when the credit is in.',
    offersTitle: 'Your offers',
    offersNone: 'No offers right now. If you have a code, write it below.',
    usesLeft: '{n} left',
    leftToSave: '{amount} left to save',
    savedSoFar: 'You have saved {amount} in fees so far.',
    codeCredit: 'A code for SMS or calls gives the credit at once.',
    packCode: 'A code for a cheaper pack',
    ownerOnly: 'Only the shop owner can buy packs and use codes.',
    creatorPage: 'This page is for shops. As a creator you pay no fee and your Studio is free.',
    creatorPagePayout: 'This page is for shops. Your Studio is free and there is no fee on your deals. ecomsbd keeps {payout} when you withdraw your ecomsbd balance.',
    feeOfOrders: 'Fees on paid commissions',
    credits: 'Discounts and corrections',
    toPay: 'To pay',
  },
  bn: {
    creatorGets: 'ক্রিয়েটর পাবেন',
    fee: 'ecomsbd ফি',
    feeRate: 'ecomsbd ফি {rate}',
    vat: 'ভ্যাট সহ',
    offer: 'অফার',
    youPay: 'আপনি দেবেন',
    creatorsFree: 'ক্রিয়েটরদের কোনো ফি নেই।',
    creatorsFreePayout: 'আপনি যা দেন তার ওপর ক্রিয়েটরের কোনো ফি নেই। ecomsbd ব্যালেন্স থেকে টাকা তোলার সময় {payout} ফি কাটা হয়।',
    perOrder: 'প্রতি ডেলিভার হওয়া অর্ডারে',
    upTo: '{name}: এখানে সর্বোচ্চ {amount} বাঁচবে।',
    review: 'ছাড়টি যাচাই হচ্ছে। সব ঠিক থাকলে টাকা ফেরত পাবেন।',
    haveCode: 'কোড আছে?',
    codeLabel: 'কোড',
    check: 'যাচাই করুন',
    use: 'কোডটি ব্যবহার করুন',
    saved: 'কোড রাখা হয়েছে। আপনার পরের পণ্য বা কাজে লাগবে।',
    savedPack: 'কোড রাখা হয়েছে। আপনার পরের প্যাকে কাজে লাগবে।',
    applied: 'হয়ে গেছে। ক্রেডিট আপনার অ্যাকাউন্টে যোগ হয়েছে।',
    verifyTitle: 'অফার পেতে ফোন যাচাই করুন: {name}',
    verifyWhy: 'এই অফার একজন একবারই পান। আমরা এসএমএসে একটি কোড পাঠাব। আপনার নম্বর আমরা রেখে দিই না।',
    phone: 'মোবাইল নম্বর',
    sendCode: 'এসএমএসে কোড পাঠান',
    smsCode: 'এসএমএসের কোড',
    verify: 'যাচাই করুন',
    verifyPhone: 'ফোন যাচাই করুন',
    phoneDone: 'ফোন যাচাই হয়েছে (শেষে {last2})।',
    until: '{date} পর্যন্ত',
    title: 'আপনার ফ্রি ওয়ার্কস্টেশন',
    subtitle: 'এখানে সবকিছু ফ্রি। শুধু ক্রিয়েটরের সাথে কাজ করলে ফি দেবেন।',
    included: 'ফ্রি, কোনো সীমা নেই',
    includedList: [
      'অর্ডার, কাস্টমার আর প্রোডাক্ট',
      'আপনার সব কুরিয়ার অ্যাকাউন্ট',
      'টিমের সদস্য',
      'লাভের হিসাব, রিপোর্ট আর এক্সপোর্ট',
      'কেনাকাটা, স্টক আর পূর্বাভাস',
      'নিজের নম্বর থেকে WhatsApp মেসেজ',
    ],
    feeLine: 'আমাদের ফি একটাই: ক্রিয়েটরের আয়ের উপর {rate}, ভ্যাট সহ। ক্রিয়েটরদের কোনো ফি নেই।',
    feeLinePayout: 'আমাদের ফি ক্রিয়েটরের আয়ের উপর {rate}, ভ্যাট সহ। আপনি যা দেন তার ওপর ক্রিয়েটরের কোনো ফি নেই। ecomsbd ব্যালেন্স থেকে টাকা তোলার সময় {payout} ফি কাটা হয়।',
    sms: 'এসএমএস',
    calls: 'কল',
    creditTitle: 'এই মাসের এসএমএস আর কল',
    freeNow: 'এসএমএস আর কল এখন ফ্রি। শুধু নিরাপত্তার জন্য দৈনিক একটি সীমা আছে।',
    later: 'এটা বদলালে {days} দিন আগে জানাব। তখন প্রতি মাসে {sms}টি এসএমএস আর {calls}টি কল ফ্রি থাকবে, ক্রিয়েটরদের সাথে কাজ করলে আরও পাবেন, আর এখানে প্যাক কেনা যাবে।',
    used: 'এই মাসে ব্যবহার',
    leftOf: 'ফ্রি {all}টির মধ্যে {left}টি বাকি',
    extra: 'বাড়তি {n}টি',
    source: {
      AD_BONUS: 'ক্রিয়েটরদের সাথে কাজের বোনাস',
      PROMO: 'অফার বা কোড থেকে',
      PAYMENT_SUBMISSION: 'আপনার কেনা প্যাক',
      PLAY: 'আপনার কেনা প্যাক',
      ADMIN_GRANT: 'ecomsbd দিয়েছে',
    } as Record<string, string>,
    expires: '{all}টির মধ্যে {left}টি বাকি, {date} পর্যন্ত',
    bonusTitle: 'ক্রিয়েটরদের সাথে কাজ করলে আরও পাবেন',
    bonus: 'এক মাসে ক্রিয়েটরদের প্রতি {amount} দিলে পরের মাসে {sms}টি এসএমএস আর {calls}টি কল পাবেন। সর্বোচ্চ {smsCap}টি এসএমএস আর {callsCap}টি কল।',
    packsTitle: 'আরও এসএমএস বা কল কিনুন',
    packsIntro: 'প্যাক ৯০ দিন চলে। কিছু না-খরচ থাকলেও টাকা ফেরত হয় না।',
    packsSend: 'আগে টাকা পাঠান, তারপর এখানে TrxID লিখুন। আমরা সাধারণত এক দিনের মধ্যে যাচাই করি।',
    packsOff: 'এখন প্যাক বিক্রি হচ্ছে না।',
    noCalls: 'আপনার দোকানে স্বয়ংক্রিয় কল এখনো চালানো যায় না, তাই কল প্যাক বিক্রি হচ্ছে না।',
    noSms: 'এখন এসএমএস পাঠানো যাচ্ছে না, তাই এসএমএস প্যাক বিক্রি হচ্ছে না।',
    callsOff: 'আপনার সেটিংসে স্বয়ংক্রিয় কল বন্ধ আছে। কেনা কল চালু না করা পর্যন্ত খরচ হবে না, তবে প্যাকের দিন চলতে থাকবে।',
    packsNoNumber: 'পেমেন্ট শিগগির চালু হবে — আমরা আমাদের বিকাশ/নগদ নম্বর যোগ করছি।',
    packsFree: 'এসএমএস আর কল এখন ফ্রি, তাই কেনার কিছু নেই।',
    packsAhead: '{date} পর্যন্ত ফ্রি — চাইলে আগেই কিনে রাখুন। এখন কেনা প্যাকের ৯০ দিন সেদিন থেকে শুরু হবে।',
    choose: 'প্যাক বেছে নিন',
    sendTo: '{amount} পাঠান এই নম্বরে',
    pay: 'TrxID পাঠান',
    paid: 'পাঠানো হয়েছে। TrxID যাচাই করে ক্রেডিট যোগ হলে আপনাকে জানাব।',
    offersTitle: 'আপনার অফার',
    offersNone: 'এখন কোনো অফার নেই। কোড থাকলে নিচে লিখুন।',
    usesLeft: '{n} বার বাকি',
    leftToSave: 'আরও {amount} বাঁচাতে পারবেন',
    savedSoFar: 'এ পর্যন্ত আপনার {amount} ফি বেঁচেছে।',
    codeCredit: 'এসএমএস বা কলের কোড দিলে ক্রেডিট সাথে সাথে যোগ হয়।',
    packCode: 'প্যাকে ছাড়ের কোড',
    ownerOnly: 'প্যাক কেনা আর কোড ব্যবহার শুধু দোকানের মালিক করতে পারেন।',
    creatorPage: 'এই পাতা দোকানের জন্য। ক্রিয়েটর হিসেবে আপনার কোনো ফি নেই, স্টুডিও ফ্রি।',
    creatorPagePayout: 'এই পাতা দোকানের জন্য। আপনার স্টুডিও ফ্রি, ডিলে কোনো ফি নেই। ecomsbd ব্যালেন্স থেকে টাকা তোলার সময় {payout} ফি কাটা হয়।',
    feeOfOrders: 'পরিশোধ করা কমিশনের ফি',
    credits: 'ছাড় ও সমন্বয়',
    toPay: 'দিতে হবে',
  },
} as const;

export type FeesCopy = (typeof feesCopy)[FeeLocale];

/** The four lines of the breakdown, in order; the offer line only when it saves something. */
export function feeLines(view: FeeView, locale: FeeLocale): { key: 'creator' | 'fee' | 'offer' | 'total'; label: string; value: string }[] {
  const c = feesCopy[locale];
  const fee = view.feeBps == null ? c.fee : fillFee(c.feeRate, { rate: pct(view.feeBps, locale) });
  return [
    { key: 'creator', label: c.creatorGets, value: taka(view.creatorPaisa, locale) },
    { key: 'fee', label: `${fee} (${c.vat})`, value: taka(view.grossPaisa, locale) },
    ...(view.discountPaisa > 0
      ? [{ key: 'offer' as const, label: view.offer ? offerName(view.offer, locale) : c.offer, value: taka(-view.discountPaisa, locale) }]
      : []),
    { key: 'total', label: c.youPay, value: taka(view.totalPaisa, locale) },
  ];
}

/** The offer a banner shows: the first that takes something off a deal. */
export const bannerOffer = (mine: MyOffers | null): MyOffer | null =>
  mine?.items.find((item) => item.use_at === 'DEAL' && item.uses_left > 0 && (item.left_paisa ?? 1) > 0) ?? null;

/** What a code's answer lets the seller do next. */
export function codeStep(answer: CodeAnswer | null, used: boolean): 'ask' | 'bad' | 'offer' | 'done' {
  if (!answer) return 'ask';
  if (!answer.valid) return 'bad';
  return used ? 'done' : 'offer';
}
