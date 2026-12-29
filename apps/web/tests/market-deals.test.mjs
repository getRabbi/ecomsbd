import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  daysUntil,
  dealsBn,
  dealsEn,
  explainLine,
  facebookShare,
  inviteLine,
  lastLine,
  offAir,
  percentOffer,
  rateLabel,
  shareCaption,
  shareLink,
  SYSTEM_MESSAGES,
  whatsappShare,
} from '../lib/market-deals.ts';
import { plural } from '../lib/plural.ts';

/**
 * V5 Phase M2 in the workstation: the deal strings, the share sheet and the
 * `/go` route (one signed call, no-store, the key never public).
 */

test('every deal string has English and Bangla', () => {
  assert.deepEqual(Object.keys(dealsBn).sort(), Object.keys(dealsEn).sort());
  for (const [key, value] of Object.entries(dealsBn)) {
    assert.ok(value.trim(), key);
  }
  for (const code of SYSTEM_MESSAGES) {
    assert.ok(dealsEn[`deal.inbox.system.${code}`], code);
  }
});

test('share links go through ecomsbd.com/go and carry the code', () => {
  assert.equal(shareLink('AB12CD3'), 'https://ecomsbd.com/go/AB12CD3');
  assert.equal(shareCaption('Panjabi', 'AB12CD3', 'RIMA', 'en'), 'Panjabi — order here: https://ecomsbd.com/go/AB12CD3 · Code: RIMA');
  assert.match(shareCaption('পাঞ্জাবি', 'AB12CD3', null, 'bn'), /অর্ডার করুন এখানে: https:\/\/ecomsbd\.com\/go\/AB12CD3$/);
  assert.equal(facebookShare('AB12CD3'), 'https://www.facebook.com/sharer/sharer.php?u=https%3A%2F%2Fecomsbd.com%2Fgo%2FAB12CD3');
  assert.ok(whatsappShare('a b').startsWith('https://wa.me/?text=a%20b'));
});

test('offers are typed as percent terms within 0-100%', () => {
  assert.deepEqual(percentOffer('12.5'), { basis: 'PERCENT', rate_bps: 1250 });
  assert.deepEqual(percentOffer('15'), { basis: 'PERCENT', rate_bps: 1500 });
  assert.equal(percentOffer('0'), null);
  assert.equal(percentOffer('abc'), null);
  assert.equal(percentOffer('150'), null);
  assert.equal(rateLabel({ basis: 'PERCENT', rate_bps: 1250 }), '12.5%');
  assert.equal(rateLabel({ basis: 'PERCENT', rate_bps: 1000 }), '10%');
  assert.equal(rateLabel({ basis: 'FIXED', fixed_paisa_per_unit: 5000 }), '৳50');
  assert.equal(rateLabel(null), '—');
});

test('the /go route makes one signed call, never caches and keeps the key server-side', () => {
  const route = readFileSync(new URL('../app/go/[code]/route.ts', import.meta.url), 'utf8');
  assert.match(route, /resolveGo\(code/);
  assert.match(route, /'Cache-Control', 'no-store'/);
  assert.doesNotMatch(route, /fetch\(/);
  const network = readFileSync(new URL('../lib/network-api.ts', import.meta.url), 'utf8');
  assert.match(network, /process\.env\.MARKET_LINK_HMAC_KEY/);
  // WP "Static public site": the signing lives in lib/market-link.ts, shared with the site Worker.
  const link = readFileSync(new URL('../lib/market-link.ts', import.meta.url), 'utf8');
  assert.match(link, /'x-market-signature': await signature\(key, `go\.\$\{code\}\.\$\{body\}`\)/);
  for (const name of ['NEXT_PUBLIC_MARKET_LINK_HMAC_KEY']) {
    assert.doesNotMatch(network + route, new RegExp(name));
  }
});

test('the hold countdown and the commission "why?" read the engine steps (M3.5)', () => {
  const now = Date.parse('2026-12-10T00:00:00Z');
  assert.equal(daysUntil('2026-12-13T00:00:00Z', now), 3);
  assert.equal(daysUntil('2026-12-12T01:00:00Z', now), 3);
  assert.equal(daysUntil('2026-12-01T00:00:00Z', now), 0);
  assert.equal(daysUntil(null, now), 0);
  const t = (key, vars = {}) => Object.entries(vars).reduce((text, [k, v]) => text.replace(`{${k}}`, String(v)), dealsEn[key]);
  const money = (paisa) => `৳${paisa / 100}`;
  assert.equal(explainLine({ step: 'rate', rate_bps: 1000, base_paisa: 100000 }, t, money), '10% of ৳1000');
  assert.equal(explainLine({ step: 'hold', days: 10 }, t, money), 'Return hold 10 days');
  assert.equal(explainLine({ step: 'fee', fee_bps: 2000 }, t, money), '');
  for (const key of Object.keys(dealsEn).filter((k) => k.startsWith('earn.'))) {
    assert.ok(dealsBn[key], key);
  }
});

test('a running deal whose listing is not live says so, and is not offered for sharing', () => {
  const contract = (status, listing) => ({ status, listing: { status: listing } });
  assert.equal(offAir(contract('ACTIVE', 'ACTIVE')), false);
  assert.equal(offAir(contract('ACTIVE', 'PAUSED')), true);
  assert.equal(offAir(contract('ACTIVE', 'REJECTED')), true);
  assert.equal(offAir(contract('ENDED', 'PAUSED')), false);
  assert.equal(offAir({ status: 'ACTIVE', listing: {} }), false);
  for (const side of ['CREATOR', 'SELLER']) assert.ok(dealsEn[`deal.offAir.${side}`] && dealsBn[`deal.offAir.${side}`]);
  const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
  const card = read('../components/market/ContractCard.tsx');
  assert.match(card, /side === 'CREATOR' && shown === 'ACTIVE'/);
  assert.match(card, /sharing && !stopped/);
  assert.match(read('../components/market-v2/StudioHome.tsx'), /item\.status === 'ACTIVE' && !offAir\(item\)/);
  assert.match(read('../app/(app)/(studio)/studio/deals/[slug]/page.tsx'), /current\.status === 'ACTIVE' && !offAir\(current\)/);
});

test('an invite says what it pays, and opens the deal', () => {
  const t = (key, vars) => dealsEn[key].replace('{amount}', vars.amount);
  const money = (paisa) => `৳${paisa / 100}`;
  const invite = { counterpart: { name: 'Noor' }, terms: { basis: 'PERCENT', rate_bps: 1000 }, per_delivered_paisa: 10000 };
  assert.equal(inviteLine(invite, t, money), 'Noor · 10% · ৳100 per delivered order');
  assert.equal(inviteLine({ counterpart: { name: 'Noor' }, terms: null }, t, money), 'Noor');
  const page = readFileSync(new URL('../app/(app)/(studio)/studio/deals/page.tsx', import.meta.url), 'utf8');
  assert.match(page, /href=\{`\/studio\/deals\/\$\{encodeURIComponent\(invite\.listing\.slug\)\}`\}/);
  // The deal's other terms, which an invite with its own rate keeps, are on the card.
  assert.match(page, /offerExtras\(invite\.terms, t, locale\)\.join/);
});

test('the inbox list words codes and offers like the open chat', () => {
  const t = (key, vars = {}) => plural(dealsEn[key], vars).replace(/\{(\w+)\}/g, (_, name) => vars[name]);
  assert.equal(lastLine(null, t), null);
  assert.equal(lastLine({ kind: 'TEXT', body: 'Hello' }, t), 'Hello');
  assert.equal(lastLine({ kind: 'SYSTEM', body: 'OFFER_ACCEPTED' }, t), 'Offer accepted.');
  assert.equal(lastLine({ kind: 'SYSTEM', body: 'A_CODE_FROM_LATER' }, t), null);
  assert.equal(lastLine({ kind: 'OFFER', body: 'OFFER PERCENT 1500' }, t), 'Offer: 15% per delivered order');
  assert.equal(lastLine({ kind: 'OFFER', body: 'OFFER FIXED 5000' }, t), 'Offer: ৳50 per delivered order');
  assert.equal(lastLine({ kind: 'SPONSORED', body: 'SPONSORED 500000' }, t), 'Sponsored post');
  for (const code of SYSTEM_MESSAGES) assert.doesNotMatch(lastLine({ kind: 'SYSTEM', body: code }, t), /_/);
});

test('one click is "1 click"', () => {
  assert.equal(plural(dealsEn['deal.clicks'], { human: 1 }), '{human} click');
  assert.equal(plural(dealsEn['deal.clicks'], { human: '1' }), '{human} click');
  assert.equal(plural(dealsEn['deal.clicks'], { human: 0 }), '{human} clicks');
  assert.equal(plural(dealsEn['deal.clicks'], { human: 12 }), '{human} clicks');
  assert.equal(plural(dealsBn['deal.clicks'], { human: 1 }), dealsBn['deal.clicks']);
});
