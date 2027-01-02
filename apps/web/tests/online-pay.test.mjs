import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';

import { eventText, methodName, onlineActions, ONLINE_STATES, reasonText, refundEffect, refundWill } from '../lib/admin-online.ts';
import { QUEUES } from '../lib/admin-menu.ts';
import { manualPaymentBn, manualPaymentEn, methodKey } from '../lib/manual-payment.ts';
import {
  BUYER_FIELDS,
  POLLS,
  POLL_MS,
  buyerProblems,
  cleanBuyer,
  chipText,
  askFor,
  intentOf,
  isOnline,
  itemName,
  onlineCopy,
  openTry,
  paymentNumber,
  resultHref,
  resultText,
  safeRedirect,
  samePurchase,
  settled,
  startRefusal,
} from '../lib/online-pay.ts';
import { parseSiteConfig } from '../lib/site-config.ts';
import { conservative } from '../lib/site-static.ts';

/** EPS hosted payments: the checkout, the result page and the staff words. Every value here is invented. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const NUMBER = '12345678901234567890';
const BUYER = { name: 'Test Buyer', email: 'buyer@example.com', phone: '01700000000', address: 'Road 1, Test Area', city: 'Dhaka', state: 'Dhaka', postcode: '1207' };
const PAYMENT = {
  merchant_txn_id: NUMBER,
  state: 'PENDING',
  purpose: 'PLAN',
  plan_code: 'starter',
  months: 1,
  pack_code: null,
  units: null,
  invoice_id: null,
  invoice_month: null,
  name_en: 'Growth',
  name_bn: 'গ্রোথ',
  amount_paisa: 49_900,
  created_at: '2026-12-30T06:00:00Z',
  money_received: false,
  paid_at: null,
  review: null,
  valid_until: null,
  checking: true,
  last_checked_at: null,
  refund_requested_at: null,
  refunded_at: null,
};
const of = (part) => ({ ...PAYMENT, ...part });
const day = (iso) => iso.slice(0, 10);

function shape(value) {
  if (value === null || typeof value !== 'object') return typeof value;
  return Object.fromEntries(Object.keys(value).sort().map((key) => [key, shape(value[key])]));
}

test('Bangla says the same things, with the same places for values', () => {
  assert.deepEqual(shape(onlineCopy.bn), shape(onlineCopy.en));
  const flat = (value) => (typeof value === 'string' ? [value] : Object.keys(value).sort().flatMap((key) => flat(value[key])));
  const [en, bn] = [flat(onlineCopy.en), flat(onlineCopy.bn)];
  en.forEach((text, at) => {
    assert.deepEqual((bn[at].match(/\{\w+\}/g) ?? []).sort(), (text.match(/\{\w+\}/g) ?? []).sort(), text);
    assert.notEqual(bn[at], text, `not translated: ${text}`);
  });
});

test('the words the operator fixed are there, and no way of paying is promised', () => {
  assert.equal(onlineCopy.en.pay, 'Pay {amount} online');
  assert.equal(onlineCopy.en.merchant, 'The payment page may show the name {merchant}. That is the business that runs ecomsbd.');
  assert.equal(onlineCopy.en.keep, 'We keep checking. You can close this page.');
  assert.equal(onlineCopy.en.method, 'Online payment (EPS)');
  for (const locale of ['en', 'bn']) {
    const { orManual, ...rest } = onlineCopy[locale];
    assert.ok(orManual);
    assert.doesNotMatch(JSON.stringify(rest), /visa|mastercard|amex|bkash|nagad|rocket|বিকাশ|নগদ|রকেট/i, locale);
  }
});

test('the buyer fields: what is wrong is named, in order, and Bangla digits are fine', () => {
  assert.deepEqual(buyerProblems(BUYER), []);
  assert.deepEqual(buyerProblems({ name: '', email: '', phone: '', address: '', city: '', state: '', postcode: '' }), [...BUYER_FIELDS]);
  assert.deepEqual(buyerProblems({ ...BUYER, phone: '০১৭০০-০০০০০০', postcode: '১২০৭' }), []);
  assert.deepEqual(cleanBuyer({ ...BUYER, name: '  Test   Buyer ', phone: '০১৭০০-০০০০০০', postcode: ' ১২০৭ ' }), BUYER);
  for (const [field, value] of [['phone', '12345'], ['email', 'a@b'], ['postcode', '0123'], ['name', '<b>x</b>'], ['address', 'x']]) {
    assert.deepEqual(buyerProblems({ ...BUYER, [field]: value }), [field], `${field} ${value}`);
  }
});

test('one intent keeps one key: another item, total or retry is another intent', () => {
  const month = { plan_code: 'starter', period: 'MONTHLY' };
  const base = intentOf(month, 100, null);
  assert.equal(intentOf({ ...month }, 100, null), base);
  for (const other of [intentOf({ ...month, period: 'YEARLY' }, 100, null), intentOf(month, 200, null), intentOf(month, 100, NUMBER), intentOf({ pack_code: 'sms_100' }, 100, null)]) {
    assert.notEqual(other, base);
  }
  const code = read('components/fees/OnlineCheckout.tsx');
  assert.match(code, /const ask = askFor\(purchase, total, kept\.current, [^\n]+newKey\);\s+kept\.current = ask;/);
  assert.match(code, /crypto\.getRandomValues/);
  assert.match(code, /if \(busy\) return;/);
  assert.match(code, /disabled=\{busy\}/);
  // Leaving the payment page proves nothing, so no text says that nothing was charged by it.
  for (const locale of ['en', 'bn']) assert.doesNotMatch(onlineCopy[locale].body.PENDING + onlineCopy[locale].body.EXPIRED, /charged|cancel|কাটা হয়নি|বাতিল/);
});

test('an earlier try is found only for the same thing, while its end is unknown', () => {
  const plan = { plan_code: 'starter', period: 'MONTHLY' };
  assert.ok(samePurchase(PAYMENT, plan) && !samePurchase(PAYMENT, { ...plan, period: 'YEARLY' }));
  assert.equal(openTry([PAYMENT], plan), PAYMENT);
  assert.equal(openTry([PAYMENT], { pack_code: 'sms_100' }), null);
  assert.equal(openTry([of({ checking: false })], plan), null);
  assert.equal(openTry([of({ state: 'REVIEW', money_received: true })], plan), null);
  assert.equal(openTry(null, plan), null);
});

test('the page leaves only for a plain https address, in the same tab', () => {
  assert.equal(safeRedirect('https://pay.example.test/x?y=1'), 'https://pay.example.test/x?y=1');
  for (const bad of [null, '', '/billing', 'http://pay.example.test/', 'javascript:alert(1)', 'https://u:p@pay.example.test/']) assert.equal(safeRedirect(bad), null, String(bad));
  const code = read('components/fees/OnlineCheckout.tsx');
  assert.match(code, /window\.location\.assign\(url\)/);
  assert.doesNotMatch(code, /window\.open|console\./);
});

test('the address names a payment by its number only; whatever else it says is not read', () => {
  assert.equal(paymentNumber(NUMBER), NUMBER);
  for (const bad of [null, '', '1234', `0${NUMBER.slice(1)}`, `${NUMBER}1`, '../../admin', 'success']) assert.equal(paymentNumber(bad), null, String(bad));
  assert.equal(resultHref(NUMBER), `/billing/online?payment=${NUMBER}`);
  const page = read('app/(app)/(shared)/billing/online/page.tsx');
  assert.deepEqual(page.match(/useSearchParams\(\)\.get\('\w+'\)/g), ["useSearchParams().get('payment')"]);
});

test('every state says what is true, and "reached us" only for confirmed money', () => {
  const reached = { en: 'Your payment has reached us, we are checking it', bn: 'আপনার টাকা আমরা পেয়েছি, এখন যাচাই করছি' };
  const all = [
    of({ state: 'CREATED' }),
    of({}),
    of({ state: 'EXPIRED' }),
    of({ state: 'EXPIRED', checking: false }),
    of({ state: 'REVIEW', review: 'CHECKING', checking: false }),
    of({ state: 'REVIEW', review: 'PAID_TWICE', checking: false }),
    of({ state: 'REVIEW', review: 'CHECKING', money_received: true }),
    of({ state: 'REVIEW', review: 'PAID_TWICE', money_received: true }),
    of({ state: 'REVIEW', review: 'INVOICE_CLAIM', money_received: true }),
    of({ state: 'REFUNDED', money_received: true, refunded_at: '2027-01-05T00:00:00Z' }),
  ];
  for (const payment of all) {
    for (const locale of ['en', 'bn']) {
      const { head, body } = resultText(payment, locale, day);
      assert.equal(head === reached[locale], payment.state === 'REVIEW' && payment.money_received, `${payment.state} ${locale}`);
      assert.ok(body && !/\{\w+\}/.test(body + chipText(payment, locale)), `${payment.state} ${locale}`);
    }
  }
  const say = (part) => resultText(of(part), 'en', day).body;
  // Not confirmed: a double payment is not claimed either.
  assert.equal(say({ state: 'REVIEW', review: 'PAID_TWICE' }), onlineCopy.en.body.CHECKING);
  assert.match(say({ state: 'EXPIRED' }), /once a day for a week/);
  assert.doesNotMatch(say({ state: 'EXPIRED', checking: false, last_checked_at: '2027-01-08T00:00:00Z' }), /once a day/);
  assert.equal(say({ state: 'EXPIRED', checking: false }), onlineCopy.en.body.NOT_STARTED);
  assert.match(say({ state: 'REFUNDED', refunded_at: '2027-01-05T00:00:00Z' }), /2027-01-05/);
  assert.match(say({ state: 'REVIEW', money_received: true, refund_requested_at: '2027-01-02T00:00:00Z' }), /not confirmed yet/);
});

test('a paid purchase says what came and until when', () => {
  const paid = { state: 'PAID', money_received: true, checking: false };
  assert.equal(resultText(of({ ...paid, valid_until: '2027-01-30T00:00:00Z' }), 'en', day).body, 'Growth is on until 2027-01-30.');
  assert.equal(resultText(of({ ...paid, purpose: 'CREDIT_PACK', name_en: '100 SMS' }), 'en', day).body, '100 SMS are in your account.');
  const fee = of({ ...paid, purpose: 'MARKET_FEE', invoice_month: '2026-11', name_en: null, name_bn: null });
  assert.match(resultText(fee, 'en', day).body, /2026-11 is settled/);
  assert.equal(itemName(fee, 'bn'), '২০২৬-১১ মাসের মার্কেটপ্লেস ফি');
  assert.equal(itemName(PAYMENT, 'en'), 'Growth, 1 month');
  assert.equal(itemName(of({ months: 12 }), 'bn'), 'গ্রোথ, ১২ মাস');
});

test('the result page asks every ten seconds for two minutes, then stops', () => {
  assert.equal(POLL_MS, 10_000);
  assert.equal(POLL_MS * POLLS, 120_000);
  for (const state of ['PAID', 'REFUNDED', 'REVIEW']) assert.ok(settled(of({ state })), state);
  assert.ok(!settled(PAYMENT) && !settled(of({ state: 'EXPIRED' })) && settled(of({ state: 'EXPIRED', checking: false })));
  const page = read('app/(app)/(shared)/billing/online/page.tsx');
  assert.match(page, /if \(done \|\| asking \|\| polls >= POLLS\) return undefined;/);
  assert.match(page, /forgetAnswers\(\);/);
});

test('refusals: a new price is shown and agreed to again', () => {
  assert.equal(startRefusal({ code: 'PRICE_CHANGED', amount_paisa: 1 }), 'changed');
  assert.equal(startRefusal({ code: 'ONLINE_PAYMENT_UNAVAILABLE', reason: 'CHANNEL' }), 'unavailable');
  assert.equal(startRefusal({ code: 'ALREADY_PAID' }), 'alreadyPaid');
  assert.equal(startRefusal({ code: 'SOMETHING' }), null);
  assert.equal(startRefusal(null), null);
  assert.match(read('components/fees/OnlineCheckout.tsx'), /const total = renamed && renamed\.from === totalPaisa \? renamed\.to : totalPaisa;/);
});

test('a way of paying is named for what it is, an unknown one neutrally', () => {
  assert.equal(manualPaymentEn[methodKey('EPS')], 'Online payment (EPS)');
  assert.equal(manualPaymentBn[methodKey('EPS')], 'অনলাইন পেমেন্ট (EPS)');
  assert.deepEqual([methodKey('BKASH'), methodKey('NAGAD'), methodKey('ROCKET')], ['mp.bkash', 'mp.nagad', 'mp.other']);
  assert.deepEqual([methodName('BKASH'), methodName('NAGAD'), methodName('EPS'), methodName('ROCKET')], ['bKash', 'Nagad', 'Online payment (EPS)', 'Other (rocket)']);
  assert.ok(isOnline({ method: 'EPS' }) && !isOnline({ method: 'BKASH' }));
  // One payment, one list: the TrxID history leaves the online ones out.
  assert.match(read('components/fees/PackShop.tsx'), /row\.pack_code && !isOnline\(row\)/);
});

test('three places offer it, each only when the server says so, with the TrxID way second', () => {
  for (const file of ['components/fees/PlansCard.tsx', 'components/fees/PackShop.tsx', 'components/seller/money/Bills.tsx']) {
    const code = read(file);
    assert.match(code, /online\?\.available \? \w+(\.\w+)?\.online : null/, file);
    assert.match(code, /<OnlineCheckout/, file);
    assert.match(code, /<details className="onlinepay__other">\s*<summary>\{(o|onlineCopy\[locale\])\.orManual\}<\/summary>/, file);
  }
  // Navigation only: no way to pay hides in the top-up link.
  assert.doesNotMatch(read('components/fees/TopUp.tsx'), /online|eps/i);
});

test('EPS pictures are ours to serve, keep their shape and show only where paying online is open', () => {
  for (const name of ['pay-with-eps', 'footer-desktop-dark', 'footer-desktop-light', 'footer-mobile-dark', 'footer-mobile-light']) {
    const file = new URL(`../public/brand/eps/${name}.png`, import.meta.url);
    assert.ok(existsSync(file), name);
    const bytes = readFileSync(file);
    assert.ok(bytes.length < 100_000, `${name}: ${bytes.length}`);
    // Re-encoded copies: no text or XMP of the original file.
    assert.doesNotMatch(bytes.toString('latin1'), /iTXt|tEXt|zTXt|xmpmeta/, name);
  }
  const size = (name) => {
    const bytes = readFileSync(new URL(`../public/brand/eps/${name}.png`, import.meta.url));
    return [bytes.readUInt32BE(16), bytes.readUInt32BE(20)];
  };
  assert.deepEqual(size('pay-with-eps'), [760, 138]);
  assert.deepEqual([size('footer-desktop-dark'), size('footer-desktop-light')], [[1900, 98], [1900, 98]]);
  assert.deepEqual([size('footer-mobile-dark'), size('footer-mobile-light')], [[900, 158], [900, 162]]);

  const on = parseSiteConfig({ money: { online_payments: true } });
  assert.equal(on.money.online_payments, true);
  assert.equal(parseSiteConfig({ money: { online_payments: 'yes' } }).money.online_payments, false);
  assert.equal(parseSiteConfig({}).money.online_payments, false);
  // The static HTML never claims it; the browser adds it when the live answer says so.
  assert.equal(conservative(on).money.online_payments, false);
  assert.match(read('components/site/live.tsx'), /useLiveConfig\(\)\?\.money\.online_payments \?\? initial\) \? <EpsStrip dark/);
  assert.match(read('components/site/Footer.tsx'), /const online = config\.money\.online_payments;[\s\S]*<LiveEps [^>]*initial=\{online\}/);
  assert.match(read('components/seller/plan/SellerPlan.tsx'), /owner && packs\.data\?\.online\?\.available \? <EpsStrip/);
});

test('staff: the queue opens the page, the buttons fit the state', () => {
  assert.equal(QUEUES.online_payments.page, '/payments/online');
  assert.ok(existsSync(new URL('../app/admin/payments/online/page.tsx', import.meta.url)));
  assert.match(ONLINE_STATES[''], /review first/);
  const row = { state: 'REVIEW', refundable_paisa: null, refund_requested_at: null, closed_at: null, paid_at: null };
  assert.deepEqual(onlineActions(row), ['check', 'close']);
  assert.deepEqual(onlineActions({ ...row, closed_at: 'x' }), ['check']);
  assert.deepEqual(onlineActions({ ...row, paid_at: 'x', refundable_paisa: 100 }), ['check', 'refund-requested', 'refunded']);
  assert.deepEqual(onlineActions({ ...row, state: 'PAID', paid_at: 'x', refundable_paisa: 100, refund_requested_at: 'x' }), ['refunded']);
  assert.deepEqual(onlineActions({ ...row, state: 'REFUNDED' }), []);
  assert.match(reasonText('PAID_TWICE'), /Return this one in full/);
  assert.equal(reasonText('SOMETHING_NEW'), 'something new');
  assert.equal(reasonText(null), null);
  assert.equal(eventText('refunded'), 'Refund recorded');
  const page = read('components/admin/OnlinePayments.tsx');
  assert.match(page, /This sends no money\. First make the full refund in the EPS dashboard/);
  assert.match(page, /const ready = seen && same &&/);
});

test('staff read in words what recording a refund does', () => {
  assert.match(refundEffect({ kind: 'NOT_DELIVERED', received_paisa: 10_000 }), /Nothing was delivered/);
  assert.equal(refundEffect({ kind: 'PACK', taken_back: 150, already_used: 50 }), '150 units taken back, 50 were already used');
  assert.match(refundEffect({ kind: 'PLAN_KEPT', why: 'TRIAL_LEFT' }), /The plan stays: the free trial still runs/);
  assert.match(refundEffect({ kind: 'PLAN_KEPT', why: 'SOMETHING_NEW' }), /look at the shop/);
  assert.equal(refundEffect(null), null);
  assert.match(refundWill({ state: 'REVIEW' }), /nothing is taken back/);
  assert.match(refundWill({ state: 'PAID' }), /taken back at once/);
  assert.match(refundWill({ state: 'PAID', purpose: 'MARKET_WALLET' }), /still free in the wallet/);
  assert.equal(refundEffect({ kind: 'WALLET', taken_paisa: 50_000, used_paisa: 100_000 }), '৳500 taken out of the wallet, ৳1000 was already set aside or paid to creators');
});

test('coming back and pressing again opens the same payment, a separate purchase does not', () => {
  const month = { plan_code: 'starter', period: 'MONTHLY' };
  let made = 0;
  const key = () => `key-${++made}`;
  const first = askFor(month, 100, null, null, false, key);
  assert.deepEqual([first.key, first.retryOf], ['key-1', null]);
  // A second click before any answer keeps the key.
  assert.equal(askFor(month, 100, first, null, false, key), first);
  // Back from the payment page: the history now lists the payment this form made.
  const mine = { ...first, number: NUMBER };
  assert.equal(askFor(month, 100, mine, NUMBER, false, key).key, 'key-1');
  // Ticked as separate, or at another total: a new request.
  const other = askFor(month, 100, mine, NUMBER, true, key);
  assert.deepEqual([other.key, other.retryOf], ['key-2', null]);
  assert.equal(askFor(month, 200, mine, NUMBER, false, key).key, 'key-3');
  // A try made elsewhere is retried as the same purchase, and that retry is kept too.
  const again = askFor(month, 100, null, NUMBER, false, key);
  assert.deepEqual([again.key, again.retryOf], ['key-4', NUMBER]);
  const later = '9'.repeat(20);
  assert.equal(askFor(month, 100, { ...again, number: later }, later, false, key).key, 'key-4');
});

test('money for the wallet: its own purchase, its own words, never called delivered goods', () => {
  const paid = { purpose: 'MARKET_WALLET', state: 'PAID', amount_paisa: 1_50_000, name_en: 'Wallet for creators', name_bn: 'ক্রিয়েটরদের ওয়ালেট', refund_requested_at: null, checking: false, money_received: true };
  assert.equal(samePurchase(paid, { wallet_paisa: 1_50_000 }), true);
  assert.equal(samePurchase(paid, { wallet_paisa: 2_00_000 }), false);
  assert.equal(resultText(paid, 'en', String).body, '৳1,500 is in your wallet for creators.');
  assert.match(resultText(paid, 'bn', String).body, /৳১,৫০০/);
  for (const locale of ['en', 'bn']) assert.equal(onlineCopy[locale].walletAgree.split('{terms}').length, 2);
});
