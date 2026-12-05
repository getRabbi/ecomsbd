import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import {
  dealsEn,
  postHref,
  SPONSOR_ACTIONS,
  SPONSOR_MAX_CHANGES,
  SPONSOR_STATES,
  sponsorActions,
  sponsorPath,
} from '../lib/market-deals.ts';

/**
 * V5 WP-M6.4 in the workstation: a sponsored post in deal chat. Each side sees
 * only its own next steps, every state and action has words, and the seller's
 * form posts the fee in paisa to the reserving endpoint.
 */

test('every sponsored state and action is worded', () => {
  for (const state of SPONSOR_STATES) {
    assert.ok(dealsEn[`deal.sponsor.state.${state}`], state);
  }
  for (const action of SPONSOR_ACTIONS) {
    assert.ok(dealsEn[`deal.sponsor.action.${action}`], action);
  }
});

test('each side gets only its own steps', () => {
  const view = (state, side, change_requests = 0) => ({ state, side, change_requests });
  assert.deepEqual(sponsorActions(view('OFFERED', 'CREATOR')), ['accept', 'decline']);
  assert.deepEqual(sponsorActions(view('OFFERED', 'SELLER')), ['withdraw']);
  assert.deepEqual(sponsorActions(view('FUNDED', 'CREATOR')), ['post', 'cancel']);
  assert.deepEqual(sponsorActions(view('FUNDED', 'SELLER')), []);
  assert.deepEqual(sponsorActions(view('POST_SUBMITTED', 'SELLER')), ['approve', 'changes']);
  assert.deepEqual(sponsorActions(view('POST_SUBMITTED', 'SELLER', SPONSOR_MAX_CHANGES)), ['approve']);
  assert.deepEqual(sponsorActions(view('POST_SUBMITTED', 'CREATOR')), []);
  for (const state of ['DISPUTED', 'RELEASED', 'REFUNDED', 'CLOSED']) {
    assert.deepEqual(sponsorActions(view(state, 'SELLER')), [], state);
    assert.deepEqual(sponsorActions(view(state, 'CREATOR')), [], state);
  }
});

test('paths and post links', () => {
  assert.equal(sponsorPath('s1', 'changes'), '/market/sponsorships/s1/request-changes');
  assert.equal(sponsorPath('s1', 'approve'), '/market/sponsorships/s1/approve');
  assert.equal(postHref('facebook.com/rima/posts/1'), 'https://facebook.com/rima/posts/1');
  assert.equal(postHref('https://www.tiktok.com/@rima/video/1'), 'https://www.tiktok.com/@rima/video/1');
});

test('the seller form reserves through the API and the chat shows the card', () => {
  const card = readFileSync(new URL('../components/market/SponsoredCard.tsx', import.meta.url), 'utf8');
  assert.match(card, /\/sponsored-offers`/);
  assert.match(card, /fee_paisa: feePaisa/);
  const inbox = readFileSync(new URL('../components/market/DealInbox.tsx', import.meta.url), 'utf8');
  assert.match(inbox, /data\?\.sponsored_offers \? <SponsoredOfferForm/);
  assert.match(inbox, /message\.kind === 'SPONSORED' && message\.sponsorship/);
});
