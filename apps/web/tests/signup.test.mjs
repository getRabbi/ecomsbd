import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { personaOptions, rememberedKind } from '../lib/me.ts';
import { safeNextPath } from '../lib/nav.ts';
import { landingFor, signupRole } from '../lib/signup.ts';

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

/** What /sign-in reads after the `/signup` config redirect, which passes the query through. */
function signInReads(query) {
  const q = new URLSearchParams(`mode=signup&${query}`);
  return { mode: q.get('mode'), as: signupRole(q.get('as')), next: safeNextPath(q.get('next')) };
}

test('/signup opens the sign-in form in sign-up mode with the role and a safe next', async () => {
  // STEP 3: a config redirect (OpenNext routing layer), not a server-rendered page.
  const config = await read('../next.config.ts');
  assert.match(config, /source: '\/signup',\s+destination: '\/sign-in\?mode=signup',\s+permanent: false,/);
  const signIn = await read('../components/login/arrival.ts');
  assert.match(signIn, /signupRole\(new URLSearchParams\(window\.location\.search\)\.get\('as'\)\)/);
  assert.match(signIn, /safeNextPath\(new URLSearchParams\(window\.location\.search\)\.get\('next'\)\)/);
  assert.deepEqual(signInReads('as=seller&next=%2Fhome'), { mode: 'signup', as: 'seller', next: '/home' });
  assert.deepEqual(signInReads('as=creator&next=%2Fstudio%3Fref%3Drima'), {
    mode: 'signup',
    as: 'creator',
    next: '/studio?ref=rima',
  });
  // Another host, or a role nobody offers, is dropped rather than followed.
  assert.deepEqual(signInReads('as=owner&next=%2F%2Fevil.example'), { mode: 'signup', as: null, next: null });
  assert.deepEqual(signInReads('as=creator&as=seller'), { mode: 'signup', as: 'creator', next: null });
});

test('D1: an account lands on the Network or the Studio, never the Workstation', () => {
  assert.equal(landingFor('seller'), '/home');
  assert.equal(landingFor('creator'), '/studio');
  assert.equal(landingFor(null), '/home');
});

test('the role survives the email round trip and is stored on the user', async () => {
  const page = await read('../app/sign-in/page.tsx');
  const form = await read('../components/login/SignUp.tsx');
  assert.match(form, /data: \{ signup_intent: role \}/);
  assert.match(page, /api\.put\('\/me\/signup-intent', \{ role: intent \}\)/);
  assert.match(page, /session\.user\?\.user_metadata\?\.signup_intent/);
  assert.match(form, /data-testid="signup-role"/);
  // The confirmation address stays the one Supabase allows.
  assert.doesNotMatch(form, /emailRedirectTo: `\$\{window\.location\.origin\}\/signup/);
  // The workspace route list lives in workspace-routes.mjs (shared with the static site's _redirects).
  const routes = await read('../workspace-routes.mjs');
  assert.match(routes, /'reset-password',\s*\/\/ WP-S4[^\n]*\n\s*'signup',/);
});

test('a creator without a workspace gets the Studio start, not the shop form (WP "Two personas": no waitlist screen)', async () => {
  const gate = await read('../components/ShopSetup.tsx');
  assert.match(gate, /if \(role === 'CREATOR'\) return <CreatorSetup profile=\{null\}/);
  const steps = await read('../components/setup/CreatorSetup.tsx');
  assert.match(steps, /api\.post<\{ tenant_id: string \}>\('\/creators', \{ display_name: name\.trim\(\), referrer_handle: ref, invite \}\)/);
  assert.doesNotMatch(gate, /feature: 'creator', channel_links/);
  assert.doesNotMatch(gate, /creator-waitlist/);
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

test('only a kind /me confirmed is remembered for the first frame', () => {
  // No browser storage here: nothing was confirmed, so no shell may be drawn from a guess.
  assert.equal(rememberedKind(), null);
});
