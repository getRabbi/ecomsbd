import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { personaOptions, workspaceMode } from '../lib/me.ts';
import { landingFor, signupRedirect, signupRole } from '../lib/signup.ts';

/**
 * WP-S4: role-based sign-up, the first-run gate by role, and the persona
 * switch. WP-S5: the workspace mode read from `/v1/me`.
 */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('the role is seller or creator, nothing else', () => {
  assert.equal(signupRole('seller'), 'seller');
  assert.equal(signupRole(' Creator '), 'creator');
  for (const value of ['admin', '', null, undefined, 3]) assert.equal(signupRole(value), null);
});

test('/signup opens the sign-in form in sign-up mode with the role and a safe next', () => {
  assert.equal(signupRedirect({ as: 'seller', next: '/home' }), '/sign-in?mode=signup&as=seller&next=%2Fhome');
  assert.equal(
    signupRedirect({ as: 'creator', next: '/studio?ref=rima' }),
    '/sign-in?mode=signup&as=creator&next=%2Fstudio%3Fref%3Drima',
  );
  // Another host, or a role nobody offers, is dropped rather than passed on.
  assert.equal(signupRedirect({ as: 'owner', next: '//evil.example' }), '/sign-in?mode=signup');
  assert.equal(signupRedirect({ as: ['creator', 'seller'] }), '/sign-in?mode=signup&as=creator');
});

test('a new account lands on Seller Home or the Studio', () => {
  assert.equal(landingFor('seller'), '/home');
  assert.equal(landingFor('creator'), '/studio');
  assert.equal(landingFor(null), '/dashboard');
});

test('the role survives the email round trip and is stored on the user', async () => {
  const page = await read('../app/sign-in/page.tsx');
  assert.match(page, /data: \{ signup_intent: role \}/);
  assert.match(page, /api\.put\('\/me\/signup-intent', \{ role: intent \}\)/);
  assert.match(page, /session\.user\?\.user_metadata\?\.signup_intent/);
  assert.match(page, /data-testid="signup-role"/);
  // The confirmation address stays the one Supabase allows.
  assert.doesNotMatch(page, /emailRedirectTo: `\$\{window\.location\.origin\}\/signup/);
  // The workspace route list lives in workspace-routes.mjs (shared with the static site's _redirects).
  const routes = await read('../workspace-routes.mjs');
  assert.match(routes, /'reset-password',\s*\/\/ WP-S4[^\n]*\n\s*'signup',/);
});

test('a creator without a workspace gets the Studio start or the waitlist, not the shop form', async () => {
  const gate = await read('../components/ShopSetup.tsx');
  assert.match(gate, /if \(me\.signup_intent === 'CREATOR'\) \{\s*return <CreatorStart \/>;/);
  assert.match(gate, /api\.post\('\/early-access', \{ feature: 'creator', channel_links: channelLinks \}\)/);
  assert.match(gate, /api\.post<\{ tenant_id: string \}>\('\/creators'/);
});

test('the waitlist takes channel links and shows support decision', async () => {
  const gate = await read('../components/ShopSetup.tsx');
  // At most five links, one per line or space; empty lines dropped.
  assert.match(gate, /\.filter\(Boolean\)\s*\.slice\(0, 5\)/);
  assert.match(gate, /data-testid="creator-waitlist-links"/);
  // The request list is read even when sign-up is open, so an approval shows.
  assert.match(gate, /useApi<[^>]*>\('\/early-access'\)/);
  assert.match(gate, /request\?\.status === 'APPROVED'/);
  assert.match(gate, /open && approved \? \(/);
  assert.match(gate, /data-testid=\{declined \? 'creator-declined' : 'creator-waitlisted'\}/);
});

const shop = (id, kind = 'SELLER', extra = {}) => ({ id, name: id, role: 'OWNER', onboarding_complete: true, kind, ...extra });
const me = (tenants, extra = {}) => ({
  user_id: 'u',
  display_name: null,
  masked_phone: null,
  locale: 'en',
  tenant_id: null,
  role: null,
  permissions: [],
  tenants,
  needs_onboarding: false,
  ...extra,
});

test('the persona switch appears only with a shop and a Studio', () => {
  assert.equal(personaOptions(null), null);
  assert.equal(personaOptions(me([shop('a')])), null);
  assert.equal(personaOptions(me([shop('a'), shop('b')])), null);
  assert.deepEqual(personaOptions(me([shop('a'), shop('s', 'CREATOR')])), [
    { kind: 'SELLER', tenantId: 'a' },
    { kind: 'CREATOR', tenantId: 's' },
  ]);
  // Two shops and a Studio: Seller opens the shop in use, else the one used last.
  const both = [shop('a'), shop('b'), shop('s', 'CREATOR')];
  assert.equal(personaOptions(me(both, { tenant_id: 'b' }))[0].tenantId, 'b');
  assert.equal(personaOptions(me(both, { tenant_id: 's', last_tenant_id: 'b' }))[0].tenantId, 'b');
});

test('the workspace mode is FULL unless a shop says NETWORK_SIMPLE', () => {
  assert.equal(workspaceMode(undefined), 'FULL');
  assert.equal(workspaceMode(shop('a')), 'FULL');
  assert.equal(workspaceMode(shop('a', 'SELLER', { workspace_mode: 'NETWORK_SIMPLE' })), 'NETWORK_SIMPLE');
  // A Studio has its own navigation; the mode never applies to it.
  assert.equal(workspaceMode(shop('s', 'CREATOR', { workspace_mode: 'NETWORK_SIMPLE' })), 'FULL');
});
