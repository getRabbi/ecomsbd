import assert from 'node:assert/strict';
import { test } from 'node:test';

import { exploreBn, exploreEn, exploreQuery, hasFilters, memberships, NO_FILTERS, wrongNumbers } from '../lib/hire-explore.ts';

const asked = (filters) => Object.fromEntries(new URLSearchParams(exploreQuery({ ...NO_FILTERS, ...filters })));

test('QA-05: a price reaches the search as the same amount, however it is typed', () => {
  for (const typed of ['2200', '২২০০', '2,200', '২,২০০', ' 2200 ']) assert.equal(asked({ max_price: typed }).max_price_paisa, '220000', typed);
  assert.equal(asked({ max_price: '৫০০০' }).max_price_paisa, asked({ max_price: '5000' }).max_price_paisa);
  assert.equal(asked({ max_price: '1,00,000' }).max_price_paisa, '10000000');
  assert.equal(asked({ max_price: '0' }).max_price_paisa, '0');
});

test('QA-05: followers and usual views read the same numbers', () => {
  for (const key of ['min_followers', 'min_median_views']) {
    for (const typed of ['12000', '১২০০০', '12,000', '১২,০০০']) assert.equal(asked({ [key]: typed })[key], '12000', `${key} ${typed}`);
  }
});

test('QA-05: a blank number is no filter; one nobody can read is named, never dropped in silence', () => {
  assert.deepEqual(wrongNumbers(NO_FILTERS), []);
  assert.deepEqual(wrongNumbers({ ...NO_FILTERS, max_price: '  ' }), []);
  assert.equal('max_price_paisa' in asked({ max_price: '' }), false);
  for (const typed of ['22,00', '2,2,00', '2200tk', '-5', '12.5', ',200', '২২০০টাকা', '99999999999']) {
    assert.deepEqual(wrongNumbers({ ...NO_FILTERS, max_price: typed }), ['max_price'], typed);
  }
  assert.deepEqual(wrongNumbers({ ...NO_FILTERS, min_followers: 'ten', max_price: 'x' }), ['min_followers', 'max_price']);
  for (const table of [exploreEn, exploreBn]) assert.ok(table['hire.ex.wrongNumber'] && table['hire.ex.maxPriceHint']);
});

test('QA-12: the cleared filters ask for nothing but the chosen order', () => {
  const cleared = { ...NO_FILTERS, sort: 'top_rated' };
  assert.equal(hasFilters(cleared), false);
  assert.equal(exploreQuery(cleared), 'sort=top_rated');
});

test('QA-10: every list a creator is in, each with its own row and note', () => {
  const creator = (handle) => ({ handle, display_name: handle });
  const lists = [
    { id: 'A', name: 'Eid', items: [{ id: 'a1', note: 'for Eid', creator: creator('rimi') }, { id: 'a2', note: null, creator: null }] },
    { id: 'B', name: 'Winter', items: [{ id: 'b1', note: 'ask about Reels', creator: creator('rimi') }, { id: 'b2', note: null, creator: creator('sumi') }] },
  ];
  assert.deepEqual(memberships(lists, 'rimi').map(({ list, item }) => [list.id, item.id, item.note]), [['A', 'a1', 'for Eid'], ['B', 'b1', 'ask about Reels']]);
  assert.deepEqual(memberships(lists, 'sumi').map(({ item }) => item.id), ['b2']);
  assert.deepEqual(memberships(lists, 'nobody'), []);
});
