import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { NO_FILTERS } from '../lib/hire-explore.ts';
import { addressOf, amountsOf, filtersOn, findPath, pageHref, readFind, SELL, sortsFor } from '../lib/seller-find.ts';
import { missingIn, offerBody } from '../lib/seller-offer.ts';

/** Seller app final, S4: Find creators, a creator's page and the offer. */
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const read = (query, hiring) => readFind(new URLSearchParams(query), hiring);

test('D8, D9: a paid goal counts only where jobs are open', () => {
  assert.equal(read('goal=SHORT_VIDEO', true).goal, 'SHORT_VIDEO');
  const off = read('goal=SHORT_VIDEO&max_price=5000&sort=lowest_price', false);
  assert.equal(off.goal, SELL);
  assert.equal(off.filters.max_price, '');
  assert.equal(off.filters.format, '');
  assert.equal(off.filters.sort, NO_FILTERS.sort);
  assert.equal(findPath(off).includes('format='), false);
  assert.deepEqual(amountsOf([{ SHORT_VIDEO: 500_000 }], SELL), []);
  assert.equal(sortsFor(SELL).includes('best_value'), false);
});

test('hires off: no price of a job and no hire button is in the page', () => {
  // One place decides it: the goal is `sell` when jobs are off, and nothing paid is drawn for it.
  assert.match(src('components/seller/creators/FindCreators.tsx'), /readFind\(params, hiring\)/);
  assert.match(src('components/seller/creators/FindCreators.tsx'), /<Goals goal=\{goal\} hiring=\{hiring\}/);
  assert.match(src('components/seller/creators/MoreWays.tsx'), /\{paid \? \(/);
  assert.match(src('components/seller/creators/MoreWays.tsx'), /priced=\{paid\}/);
  const page = src('components/seller/creators/CreatorProfile.tsx');
  assert.match(page, /const jobs = featureOpen\(me, 'direct_hire'\) && can\('hire\.manage'\)/);
  assert.match(page, /\{hiring && pack && goal !== SELL \? \(\s*<HireOffer/);
  assert.match(page, /onHire=\{hiring \? /);
  assert.match(page, /<AlsoLookAt key=\{handle\} handle=\{handle\} priced=\{jobs\}/);
});

test('the address keeps the search; links from before still open the right list', () => {
  const find = read('goal=SHORT_VIDEO&niche=fashion&q=rima&verified=1&compare=a,b,c,d,e,a', true);
  assert.deepEqual(find.compare, ['a', 'b', 'c', 'd']);
  assert.equal(filtersOn(find), 2);
  assert.deepEqual(addressOf({ ...find.filters, niche: '' }), { q: 'rima', platform: null, niche: null, verified: '1', available: null, min_followers: null, min_median_views: null, max_price: null, sort: null });
  assert.equal(read('tab=shortlists', true).tab, 'saved');
  assert.equal(read('tab=following', true).following, true);
  assert.equal(read('format=LIVE_SELLING', true).goal, 'LIVE_SELLING');
  assert.match(findPath(read('tab=working', false)), /working=true/);
  assert.match(findPath(read('tab=new', false)), /new=true/);
  assert.equal(pageHref('rima', SELL), '/creators/profile?handle=rima&goal=sell');
});

const offer = { packageId: 'p1', rush: false, listingId: '', words: ' Show it in daylight. ', draftDue: '2027-01-20', advanceBps: 2_500, consent: true };
const quote = { funding_paisa: 500_000, total_paisa: 575_000, max_advance_paisa: 250_000, protection: 'DIRECT_UNPROTECTED', problem: null };

test('the sum shown is the sum sent', () => {
  const body = offerBody('rima', offer, quote, 4);
  assert.equal(body.total_paisa, 575_000);
  assert.equal(body.advance_bps, 2_500);
  assert.equal(body.instructions, 'Show it in daylight.');
  assert.equal(body.draft_due, '2027-01-20');
  assert.equal(offerBody('rima', offer, { ...quote, max_advance_paisa: 0 }, 4).advance_bps, 0);
  const panel = src('components/seller/creators/HireOffer.tsx');
  assert.match(panel, /const sum = quote \? money\(quote\.total_paisa\) : ''/);
  assert.match(panel, /data-testid="hire-total">\{sum\}</);
});

test('nothing is sent while something is missing', () => {
  assert.equal(missingIn(offer, quote, false), null);
  assert.equal(missingIn(offer, quote, true), 'product');
  assert.equal(missingIn({ ...offer, consent: false }, quote, false), 'consent');
  assert.equal(missingIn(offer, null, false), 'price');
  assert.equal(missingIn(offer, { ...quote, problem: 'NOT_OPEN' }, false), 'price');
});

test('another price now: the new sum is shown and nothing was sent', () => {
  const panel = src('components/seller/creators/HireOffer.tsx');
  const caught = panel.slice(panel.indexOf("reason === 'quote_changed'"), panel.indexOf('} finally {'));
  assert.match(caught, /setNotice\('changed'\)/);
  assert.match(caught, /setAgain/);
  assert.equal(/api\.post|send\(\)/.test(caught), false);
});
