/**
 * Paying on the hosted page (EPS): types, copy and rules, for the web only.
 *
 * Self-contained (no value imports) so `npm test` can load it with Node's type stripping. The
 * server decides who may pay, what it costs and whether it was paid; nothing here grants
 * anything, and coming back from the payment page is never read as "paid".
 */

export type OnlineLocale = 'en' | 'bn';
export type OnlineState = 'CREATED' | 'PENDING' | 'PAID' | 'EXPIRED' | 'REVIEW' | 'REFUNDED';

/** `online` of `/billing/plan-options`, `/billing/packs` and `/market/fee-invoices`. */
export interface OnlineOffer {
  available: boolean;
  reason: string | null;
  /** The business name the payment page may show. */
  merchant_name: string | null;
}

/** Exactly one thing to pay for. */
export type Purchase = { plan_code: string; period: 'MONTHLY' | 'YEARLY' } | { pack_code: string } | { invoice_id: string } | { wallet_paisa: number };

/** `GET /v1/billing/online` and `/billing/online/{number}`. */
export interface OnlinePayment {
  merchant_txn_id: string;
  state: OnlineState;
  purpose: 'PLAN' | 'CREDIT_PACK' | 'MARKET_FEE' | 'MARKET_WALLET';
  plan_code: string | null;
  months: number | null;
  pack_code: string | null;
  units: number | null;
  invoice_id: string | null;
  invoice_month: string | null;
  name_en: string | null;
  name_bn: string | null;
  amount_paisa: number;
  created_at: string;
  /** The provider confirmed the money. Only then may a page say that it reached us. */
  money_received: boolean;
  paid_at: string | null;
  review: 'PAID_TWICE' | 'INVOICE_CLAIM' | 'CHECKING' | null;
  valid_until: string | null;
  checking: boolean;
  last_checked_at: string | null;
  refund_requested_at: string | null;
  refunded_at: string | null;
}

export interface StartAnswer {
  payment: OnlinePayment;
  action: 'REDIRECT' | 'WAIT' | 'RETRY' | 'DONE';
  redirect_url: string | null;
}

export interface Buyer {
  name: string;
  email: string;
  phone: string;
  address: string;
  city: string;
  state: string;
  postcode: string;
}

export const BUYER_FIELDS = ['name', 'phone', 'email', 'address', 'city', 'state', 'postcode'] as const;
export const EMPTY_BUYER: Buyer = { name: '', email: '', phone: '', address: '', city: '', state: '', postcode: '' };

/** The result page asks this often, this many times; then the worker goes on alone. */
export const POLL_MS = 10_000;
export const POLLS = 12;

/** The public Terms page, on this site in both languages. */
export const TERMS = { en: '/terms', bn: '/terms/bn' } as const;

/** A payment form that just opened gets the focus, with its first line in view: it can be taller than a phone. */
export function showForm(id: string): void {
  window.requestAnimationFrame(() => {
    const form = document.getElementById(id);
    form?.focus({ preventScroll: true });
    form?.scrollIntoView({ block: 'start' });
  });
}

export const RESULT_PATH = '/billing/online';
export const resultHref = (number: string): string => `${RESULT_PATH}?payment=${number}`;

const BANGLA_DIGITS = '০১২৩৪৫৬৭৮৯';
const ascii = (value: string): string => value.replace(/[০-৯]/g, (digit) => String(BANGLA_DIGITS.indexOf(digit)));

/** Our own payment number as it stands in the address, or null. */
export function paymentNumber(value: string | null | undefined): string | null {
  return value && /^[1-9][0-9]{19}$/.test(value) ? value : null;
}

/** What is sent: spaces trimmed, Bangla digits as ASCII where a number is meant. */
export function cleanBuyer(raw: Buyer): Buyer {
  const text = (value: string) => value.trim().replace(/\s+/g, ' ');
  return {
    name: text(raw.name),
    email: raw.email.trim(),
    phone: ascii(raw.phone).replace(/[\s-]/g, ''),
    address: text(raw.address),
    city: text(raw.city),
    state: text(raw.state),
    postcode: ascii(raw.postcode).trim(),
  };
}

/** The fields to correct, in the form's order. The server checks all of it again. */
export function buyerProblems(raw: Buyer): (keyof Buyer)[] {
  const buyer = cleanBuyer(raw);
  const plain = (value: string, most: number) => value.length >= 2 && value.length <= most && !/[<>\u0000-\u001f]/.test(value);
  const good: Record<keyof Buyer, boolean> = {
    name: plain(buyer.name, 100),
    phone: /^(?:\+?88)?01[3-9]\d{8}$/.test(buyer.phone),
    email: buyer.email.length <= 120 && /^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,50}\.[A-Za-z]{2,24}$/.test(buyer.email),
    address: plain(buyer.address, 200) && buyer.address.length >= 3,
    city: plain(buyer.city, 60),
    state: plain(buyer.state, 60),
    postcode: /^[1-9][0-9]{3}$/.test(buyer.postcode),
  };
  return BUYER_FIELDS.filter((field) => !good[field]);
}

/** One click, one payment: the same intent keeps its key, another one gets a new key. */
export function intentOf(purchase: Purchase, totalPaisa: number, retryOf: string | null): string {
  return JSON.stringify([purchase, totalPaisa, retryOf]);
}

export function samePurchase(payment: OnlinePayment, purchase: Purchase): boolean {
  if ('invoice_id' in purchase) return payment.invoice_id === purchase.invoice_id;
  if ('wallet_paisa' in purchase) return payment.purpose === 'MARKET_WALLET' && payment.amount_paisa === purchase.wallet_paisa;
  if ('pack_code' in purchase) return payment.pack_code === purchase.pack_code;
  return payment.plan_code === purchase.plan_code && payment.months === (purchase.period === 'YEARLY' ? 12 : 1);
}

/** The newest earlier try for the same thing whose end nobody knows yet. */
export function openTry(payments: OnlinePayment[] | null | undefined, purchase: Purchase): OnlinePayment | null {
  return (payments ?? []).find((payment) => payment.checking && !payment.money_received && samePurchase(payment, purchase)) ?? null;
}

/** What this form asked for last: its key, and the payment that came of it. */
export interface Asked {
  intent: string;
  key: string;
  retryOf: string | null;
  number: string | null;
}

/**
 * The request the pay button sends now. The same wish keeps its key, so a buyer who comes back with
 * the browser's Back button and presses again gets the payment page that is already open, not a
 * second one. A separate purchase, another total or an earlier try from elsewhere is a new request.
 */
export function askFor(purchase: Purchase, total: number, asked: Asked | null, earlier: string | null, separate: boolean, newKey: () => string): Asked {
  const mine = asked !== null && asked.number !== null && asked.number === earlier;
  const retryOf = separate ? null : mine ? asked.retryOf : earlier;
  const intent = `${intentOf(purchase, total, retryOf)}${separate ? ' separate' : ''}`;
  return asked?.intent === intent ? asked : { intent, key: newKey(), retryOf, number: null };
}

/** Leave the page only for an https address; which host it is was checked by the server. */
export function safeRedirect(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && !parsed.username && !parsed.password ? parsed.toString() : null;
  } catch {
    return null;
  }
}

/** Whether the page should go on asking by itself. */
export const settled = (payment: OnlinePayment): boolean => payment.state === 'PAID' || payment.state === 'REFUNDED' || payment.state === 'REVIEW' || !payment.checking;

export type OnlineTone = 'good' | 'warn' | 'bad' | 'neutral';

export function stateTone(payment: OnlinePayment): OnlineTone {
  if (payment.state === 'PAID') return 'good';
  if (payment.state === 'EXPIRED') return 'neutral';
  if (payment.state === 'REFUNDED') return 'neutral';
  return 'warn';
}

export const onlineCopy = {
  en: {
    method: 'Online payment (EPS)',
    strip: 'Online payments are handled by EPS (Easy Payment System)',
    pay: 'Pay {amount} online',
    title: 'Pay online',
    once: 'You pay this once. It does not renew by itself.',
    walletOnce: 'Your creators are paid from this money. We never add more by ourselves.',
    month: '1 month',
    year: '12 months',
    lasts: 'Lasts 90 days',
    open: 'Pay online',
    invoice: 'Marketplace fee for {month}',
    total: 'Total',
    merchant: 'The payment page may show the name {merchant}. That is the business that runs ecomsbd.',
    shared: 'The payment page asks who is paying. These details are sent to EPS, the payment company, for this payment.',
    fields: {
      name: 'Name',
      phone: 'Mobile number',
      email: 'E-mail',
      address: 'Address',
      city: 'City or upazila',
      state: 'District',
      postcode: 'Post code',
    },
    fixes: {
      name: 'Write the name of the person who pays.',
      phone: 'Write an 11-digit Bangladeshi mobile number.',
      email: 'Write a full e-mail address.',
      address: 'Write the street or area.',
      city: 'Write the city or upazila.',
      state: 'Write the district.',
      postcode: 'Four digits, for example 1207.',
    },
    agree: 'I agree to the {terms} and the refund rule: a purchase is not refunded, but money taken twice, or for something we did not deliver, is returned in full.',
    walletAgree: 'I agree to the {terms}. What is still free in the wallet is sent back when I ask for it.',
    terms: 'Terms',
    agreeFirst: 'Tick this to go on.',
    going: 'Opening the payment page…',
    changed: 'The price has changed. The total is now {amount}. Check it and press the button again.',
    notStarted: 'The payment page did not open and nothing was charged. Please try again.',
    unavailable: 'Paying online is not available right now.',
    alreadyPaid: 'This is already paid.',
    pending: 'You started to pay for this on {date}. If you did pay, wait: we find out by ourselves and deliver it.',
    pendingAgain: 'Paying again counts as the same purchase. If both payments go through, one is returned in full.',
    separate: 'This is another, separate purchase',
    see: 'See that payment',
    orManual: 'Or send the money yourself by bKash / Nagad',
    history: 'Your online payments',
    none: 'No online payments yet.',
    all: 'See all online payments',
    back: 'Back to plans and packs',
    backInvoices: 'Back to fee invoices',
    backWallet: 'Back to payments',
    again: 'Check again',
    checkedNow: 'Checked just now.',
    number: 'Payment number',
    keep: 'We keep checking. You can close this page.',
    head: {
      PAID: 'Paid. It is delivered.',
      PENDING: 'We are checking your payment',
      EXPIRED: 'We have not seen a payment',
      REVIEW: 'We are looking at this payment',
      REVIEW_MONEY: 'Your payment has reached us, we are checking it',
      REFUNDED: 'Refunded',
    },
    body: {
      PLAN: '{name} is on until {date}.',
      PACK: '{n} are in your account.',
      FEE: 'The marketplace fee for {month} is settled.',
      WALLET: '{amount} is in your wallet for creators.',
      PENDING: 'We are asking the payment company. If you left its page without paying, you can start again.',
      EXPIRED: 'The payment company has not confirmed any money for this. If money did leave your account, do not pay again: we look once a day for a week, and deliver it when it shows.',
      EXPIRED_OVER: 'The payment company has not confirmed any money for this. If money did leave your account, write to support with the payment number.',
      NOT_STARTED: 'The payment page did not open and nothing was charged.',
      PAID_TWICE: 'This purchase was paid for twice. You have it once, and we return this payment in full.',
      INVOICE_CLAIM: 'You also sent a TrxID for this invoice. A person checks both and returns what was paid too much.',
      CHECKING_MONEY: 'A person finishes it by hand. You do not need to pay again.',
      CHECKING: 'The answer of the payment company does not fit this payment, so a person looks at it. Please do not pay again before we tell you.',
      REFUNDED: 'The full amount was sent back on {date}. Your bank or wallet may need some days to show it.',
      REFUND_ASKED: 'A refund was asked for on {date}. It is not confirmed yet.',
    },
    chip: {
      PAID: 'Paid',
      PENDING: 'Checking',
      EXPIRED: 'Not paid',
      REVIEW: 'With our team',
      REFUNDED: 'Refunded',
    },
  },
  bn: {
    method: 'অনলাইন পেমেন্ট (EPS)',
    strip: 'অনলাইন পেমেন্ট নেয় EPS (Easy Payment System)',
    pay: 'অনলাইনে {amount} পেমেন্ট করুন',
    title: 'অনলাইনে পেমেন্ট',
    once: 'এটি একবারের পেমেন্ট। নিজে থেকে আবার কাটা হবে না।',
    walletOnce: 'এই টাকা থেকেই আপনার ক্রিয়েটররা টাকা পাবেন। আমরা নিজে থেকে আর টাকা নিই না।',
    month: '১ মাস',
    year: '১২ মাস',
    lasts: '৯০ দিন চলে',
    open: 'অনলাইনে পেমেন্ট করুন',
    invoice: '{month} মাসের মার্কেটপ্লেস ফি',
    total: 'মোট',
    merchant: 'পেমেন্ট পেজে {merchant} নামটি দেখা যেতে পারে। এই ব্যবসাটিই ecomsbd চালায়।',
    shared: 'কে পেমেন্ট করছেন, পেমেন্ট পেজ তা জানতে চায়। এই তথ্যগুলো শুধু এই পেমেন্টের জন্য EPS নামের পেমেন্ট কোম্পানির কাছে যায়।',
    fields: {
      name: 'নাম',
      phone: 'মোবাইল নম্বর',
      email: 'ই-মেইল',
      address: 'ঠিকানা',
      city: 'শহর বা উপজেলা',
      state: 'জেলা',
      postcode: 'পোস্ট কোড',
    },
    fixes: {
      name: 'যিনি পেমেন্ট করছেন তাঁর নাম লিখুন।',
      phone: '১১ সংখ্যার বাংলাদেশি মোবাইল নম্বর লিখুন।',
      email: 'পুরো ই-মেইল ঠিকানা লিখুন।',
      address: 'রাস্তা বা এলাকার নাম লিখুন।',
      city: 'শহর বা উপজেলার নাম লিখুন।',
      state: 'জেলার নাম লিখুন।',
      postcode: 'চার সংখ্যা, যেমন ১২০৭।',
    },
    agree: 'আমি {terms} আর টাকা ফেরতের নিয়ম মানছি: কেনা জিনিসের টাকা ফেরত হয় না, তবে দুবার কাটা টাকা বা না-পাওয়া জিনিসের টাকা পুরোটাই ফেরত দেওয়া হয়।',
    walletAgree: 'আমি {terms} মানছি। ওয়ালেটে যা খালি আছে, চাইলে তা ফেরত পাব।',
    terms: 'শর্তাবলি',
    agreeFirst: 'এগোতে হলে এখানে টিক দিন।',
    going: 'পেমেন্ট পেজ খোলা হচ্ছে…',
    changed: 'দাম বদলেছে। এখন মোট {amount}। দেখে আবার বোতামে চাপুন।',
    notStarted: 'পেমেন্ট পেজ খোলেনি, কোনো টাকা কাটা হয়নি। আবার চেষ্টা করুন।',
    unavailable: 'এখন অনলাইনে পেমেন্ট নেওয়া যাচ্ছে না।',
    alreadyPaid: 'এটির পেমেন্ট আগেই হয়ে গেছে।',
    pending: 'এটির জন্য আপনি {date} তারিখে পেমেন্ট শুরু করেছিলেন। টাকা দিয়ে থাকলে অপেক্ষা করুন: আমরা নিজেরাই জেনে নিয়ে জিনিসটি দিয়ে দেব।',
    pendingAgain: 'আবার পেমেন্ট করলে সেটি একই কেনাকাটা ধরা হবে। দুটি পেমেন্টই হয়ে গেলে একটির পুরো টাকা ফেরত পাবেন।',
    separate: 'এটি আলাদা আরেকটি কেনাকাটা',
    see: 'ওই পেমেন্টটি দেখুন',
    orManual: 'অথবা নিজে বিকাশ / নগদে টাকা পাঠান',
    history: 'আপনার অনলাইন পেমেন্ট',
    none: 'এখনো কোনো অনলাইন পেমেন্ট নেই।',
    all: 'সব অনলাইন পেমেন্ট দেখুন',
    back: 'প্ল্যান আর প্যাকে ফিরে যান',
    backInvoices: 'ফি ইনভয়েসে ফিরে যান',
    backWallet: 'পেমেন্টে ফিরে যান',
    again: 'আবার দেখুন',
    checkedNow: 'এইমাত্র দেখা হয়েছে।',
    number: 'পেমেন্ট নম্বর',
    keep: 'আমরা দেখতে থাকব। আপনি পেজটি বন্ধ করতে পারেন।',
    head: {
      PAID: 'পেমেন্ট হয়েছে। জিনিসটি পেয়ে গেছেন।',
      PENDING: 'আপনার পেমেন্ট দেখা হচ্ছে',
      EXPIRED: 'আমরা কোনো পেমেন্ট পাইনি',
      REVIEW: 'আমরা এই পেমেন্টটি দেখছি',
      REVIEW_MONEY: 'আপনার টাকা আমরা পেয়েছি, এখন যাচাই করছি',
      REFUNDED: 'টাকা ফেরত দেওয়া হয়েছে',
    },
    body: {
      PLAN: '{name} প্ল্যান {date} পর্যন্ত চালু।',
      PACK: '{n} আপনার অ্যাকাউন্টে যোগ হয়েছে।',
      FEE: '{month} মাসের মার্কেটপ্লেস ফি পরিশোধ হয়েছে।',
      WALLET: 'ক্রিয়েটরদের ওয়ালেটে {amount} যোগ হয়েছে।',
      PENDING: 'আমরা পেমেন্ট কোম্পানির কাছে জেনে নিচ্ছি। টাকা না দিয়ে ওই পেজ থেকে চলে এলে আবার শুরু করতে পারেন।',
      EXPIRED: 'পেমেন্ট কোম্পানি এটির জন্য কোনো টাকা নিশ্চিত করেনি। টাকা কাটা গিয়ে থাকলে আবার পেমেন্ট করবেন না: আমরা এক সপ্তাহ প্রতিদিন দেখব, আর পেলেই জিনিসটি দিয়ে দেব।',
      EXPIRED_OVER: 'পেমেন্ট কোম্পানি এটির জন্য কোনো টাকা নিশ্চিত করেনি। টাকা কাটা গিয়ে থাকলে পেমেন্ট নম্বরসহ সাপোর্টে লিখুন।',
      NOT_STARTED: 'পেমেন্ট পেজ খোলেনি, কোনো টাকা কাটা হয়নি।',
      PAID_TWICE: 'এই কেনাকাটার টাকা দুবার দেওয়া হয়েছে। জিনিসটি আপনি একবার পেয়েছেন, এই পেমেন্টের পুরো টাকা আমরা ফেরত দেব।',
      INVOICE_CLAIM: 'এই ইনভয়েসের জন্য আপনি একটি TrxID-ও পাঠিয়েছেন। আমাদের একজন দুটিই দেখে বাড়তি টাকা ফেরত দেবেন।',
      CHECKING_MONEY: 'আমাদের একজন এটি নিজে হাতে শেষ করবেন। আবার পেমেন্ট করতে হবে না।',
      CHECKING: 'পেমেন্ট কোম্পানির উত্তর এই পেমেন্টের সাথে মেলে না, তাই আমাদের একজন দেখছেন। আমরা জানানোর আগে আবার পেমেন্ট করবেন না।',
      REFUNDED: '{date} তারিখে পুরো টাকা ফেরত পাঠানো হয়েছে। ব্যাংক বা ওয়ালেটে দেখাতে কয়েক দিন লাগতে পারে।',
      REFUND_ASKED: '{date} তারিখে টাকা ফেরতের অনুরোধ করা হয়েছে। এখনো নিশ্চিত হয়নি।',
    },
    chip: {
      PAID: 'পেমেন্ট হয়েছে',
      PENDING: 'দেখা হচ্ছে',
      EXPIRED: 'পেমেন্ট হয়নি',
      REVIEW: 'আমাদের টিম দেখছে',
      REFUNDED: 'ফেরত দেওয়া হয়েছে',
    },
  },
} as const;

export type OnlineCopy = (typeof onlineCopy)[OnlineLocale];

const fill = (text: string, values: Record<string, string>): string => text.replace(/\{(\w+)\}/g, (_all, key: string) => values[key] ?? '');

type Shown = keyof OnlineCopy['chip'];
const shownState = (payment: OnlinePayment): Shown => (payment.state === 'CREATED' ? 'PENDING' : payment.state);

export const chipText = (payment: OnlinePayment, locale: OnlineLocale): string => onlineCopy[locale].chip[shownState(payment)];

const digits = (text: string, locale: OnlineLocale): string => (locale === 'bn' ? text.replace(/[0-9]/g, (d) => BANGLA_DIGITS[Number(d)] ?? d) : text);

/** What was bought, in a few words. */
export function itemName(payment: OnlinePayment, locale: OnlineLocale): string {
  const c = onlineCopy[locale];
  if (payment.purpose === 'MARKET_FEE') return fill(c.invoice, { month: digits(payment.invoice_month ?? '', locale) });
  const name = (locale === 'bn' ? payment.name_bn : payment.name_en) ?? '';
  return payment.purpose === 'PLAN' ? `${name}, ${payment.months === 12 ? c.year : c.month}` : name;
}

/**
 * The heading and the text of one payment. "Your payment has reached us" is only said when the
 * provider confirmed the money.
 */
export function resultText(payment: OnlinePayment, locale: OnlineLocale, date: (iso: string) => string): { head: string; body: string } {
  const c = onlineCopy[locale];
  const name = (locale === 'bn' ? payment.name_bn : payment.name_en) ?? '';
  switch (payment.state) {
    case 'PAID': {
      const body =
        payment.purpose === 'PLAN'
          ? payment.valid_until
            ? fill(c.body.PLAN, { name, date: date(payment.valid_until) })
            : name
          : payment.purpose === 'CREDIT_PACK'
            ? fill(c.body.PACK, { n: name })
            : payment.purpose === 'MARKET_WALLET'
              ? fill(c.body.WALLET, { amount: digits(`৳${(payment.amount_paisa / 100).toLocaleString('en-IN')}`, locale) })
              : fill(c.body.FEE, { month: digits(payment.invoice_month ?? '', locale) });
      const asked = payment.refund_requested_at ? ` ${fill(c.body.REFUND_ASKED, { date: date(payment.refund_requested_at) })}` : '';
      return { head: c.head.PAID, body: body + asked };
    }
    case 'REFUNDED':
      return { head: c.head.REFUNDED, body: fill(c.body.REFUNDED, { date: payment.refunded_at ? date(payment.refunded_at) : '' }) };
    case 'REVIEW': {
      const head = payment.money_received ? c.head.REVIEW_MONEY : c.head.REVIEW;
      if (payment.refund_requested_at) return { head, body: fill(c.body.REFUND_ASKED, { date: date(payment.refund_requested_at) }) };
      if (payment.review === 'PAID_TWICE' && payment.money_received) return { head, body: c.body.PAID_TWICE };
      if (payment.review === 'INVOICE_CLAIM' && payment.money_received) return { head, body: c.body.INVOICE_CLAIM };
      return { head, body: payment.money_received ? c.body.CHECKING_MONEY : c.body.CHECKING };
    }
    case 'EXPIRED':
      // Never checked and never will be: the payment page did not open at all.
      if (!payment.checking && !payment.last_checked_at) return { head: c.head.EXPIRED, body: c.body.NOT_STARTED };
      return { head: c.head.EXPIRED, body: payment.checking ? c.body.EXPIRED : c.body.EXPIRED_OVER };
    default:
      return { head: c.head.PENDING, body: c.body.PENDING };
  }
}

/** The sentence for a refused start, from the API's `details`. */
export function startRefusal(details: Record<string, unknown> | null): 'changed' | 'unavailable' | 'alreadyPaid' | null {
  switch (details?.code) {
    case 'PRICE_CHANGED':
      return 'changed';
    case 'ONLINE_PAYMENT_UNAVAILABLE':
      return 'unavailable';
    case 'ALREADY_PAID':
      return 'alreadyPaid';
    default:
      return null;
  }
}

/** A manual list row that the online list already shows. */
export const isOnline = (row: { method: string }): boolean => row.method === 'EPS';
