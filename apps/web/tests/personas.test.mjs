import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { creatorActs, gateFor, navPath, personaLinks, rememberInvite, forgetInvite } from '../lib/personas.ts';

/** WP "Two personas, one key": the gate on actions, the avatar menu, the invite link. */

test('an action is open when the API would allow it; otherwise the button says why', () => {
  assert.equal(gateFor('NONE', true), 'open'); // the flag decides, as the API does
  assert.equal(gateFor('APPROVED', true), 'open');
  assert.equal(gateFor('NONE', false), 'request');
  assert.equal(gateFor(undefined, false), 'request');
  assert.equal(gateFor('REQUESTED', false), 'pending');
  assert.equal(gateFor('DECLINED', false), 'declined');
  assert.equal(gateFor('APPROVED', false), 'closed'); // approved, the platform switch still off
});

test('R2 R3: a creator acts only once the Studio is verified', () => {
  assert.equal(creatorActs({ network_status: 'APPROVED' }), true);
  assert.equal(creatorActs({ network_status: 'NONE' }), false);
  assert.equal(creatorActs({ network_status: 'REQUESTED' }), false);
  assert.equal(creatorActs({ network_status: 'DECLINED' }), false);
});

const me = (tenants, extra = {}) => ({ user_id: 'u', tenant_id: tenants[0]?.id ?? null, tenants, permissions: [], ...extra });
const shop = { id: 's1', name: 'Shop', role: 'OWNER', onboarding_complete: true, kind: 'SELLER' };
const studio = { id: 'c1', name: 'Studio', role: 'OWNER', onboarding_complete: true, kind: 'CREATOR' };

test('the avatar menu: switch when both exist, otherwise create the other', () => {
  assert.deepEqual(personaLinks(me([shop, studio]), shop), {
    switchTo: { kind: 'CREATOR', tenantId: 'c1', name: 'Studio' },
    createCreator: false,
    openShop: false,
  });
  assert.deepEqual(personaLinks(me([studio, shop]), studio), {
    switchTo: { kind: 'SELLER', tenantId: 's1', name: 'Shop' },
    createCreator: false,
    openShop: false,
  });
  assert.equal(personaLinks(me([shop]), shop).createCreator, true);
  assert.equal(personaLinks(me([studio]), studio).openShop, true);
  assert.deepEqual(personaLinks(null, null), { switchTo: null, createCreator: false, openShop: false });
});

test('an invite link is kept across sign-in; a malformed one is ignored', () => {
  const store = new Map();
  const kv = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k) };
  const token = `${'a'.repeat(32)}.Abc_def-123`;
  assert.equal(rememberInvite(`?invite=${token}`, kv), token);
  assert.equal(rememberInvite('', kv), token);
  forgetInvite(kv);
  assert.equal(rememberInvite('?invite=<script>', kv), null);
});

test('Studio sub-pages light their sidebar entry', () => {
  assert.equal(navPath('/studio/hires/123'), '/studio/work');
  assert.equal(navPath('/studio/rate-card'), '/studio/profile');
  assert.equal(navPath('/creators/profile'), '/creators/explore');
  assert.equal(navPath('/studio/brands'), '/studio/brands');
  // Q-3: every seller page without its own nav entry still names itself in the tab and lights an entry.
  assert.equal(navPath('/creators/applications'), '/creators/deals');
  assert.equal(navPath('/creators/contracts'), '/creators/deals');
  assert.equal(navPath('/creators/disputes'), '/creators/money');
  assert.equal(navPath('/creators/reviews'), '/creators/reviews'); // on the menu itself
  assert.equal(navPath('/studio/reviews'), '/studio/profile');
  assert.equal(navPath('/creators/settings'), '/creators/account');
  assert.equal(navPath('/creators/overlays'), '/creators/hires');
});

test('E2: Analytics of an unverified shop says "Verify your account", never a role error', async () => {
  const page = await readFile(new URL('../app/(app)/(seller)/analytics/page.tsx', import.meta.url), 'utf8');
  // The gate calls the API only once the feature is open for the shop (as on Deals).
  assert.match(page, /<NetworkGate feature="deals" screen="analytics">\s*<SellerAnalytics \/>/);
});
