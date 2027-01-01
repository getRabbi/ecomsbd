import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { VERIFY_HREF, VERIFY_ITEMS, verificationState, verifyHref } from '../lib/personas.ts';

/** Round 2 F2: roles from the first second (R1), one-tap switching (R2), verification (R3). */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('R1: a creator sign-up never yields a shop; no known role shows the chooser, never the shop form', async () => {
  const gate = await read('../components/ShopSetup.tsx');
  assert.match(gate, /return <FirstWorkspace role=\{me\.signup_intent\} \/>;/);
  const body = gate.slice(gate.indexOf('function FirstWorkspace'), gate.indexOf('export function FullPageMessage'));
  const creator = body.indexOf("role === 'CREATOR'");
  const seller = body.indexOf("role === 'SELLER'");
  const chooser = body.indexOf('data-testid="role-chooser"');
  assert.ok(creator > 0 && seller > creator && chooser > seller, 'CREATOR → Studio start, SELLER → shop, no role → chooser');
  assert.match(body, /data-testid=\{`role-\$\{value\}`\}/);
  assert.match(body, /api\.put\('\/me\/signup-intent', \{ role: next \}\)/);
});

test('R1: a failed sign-up intent is shown with a retry, never a fall back to the shop form', async () => {
  const page = await read('../app/sign-in/page.tsx');
  assert.match(page, /data-testid="signup-intent-failed"/);
  assert.match(page, /unsaved: saved \? null : intent/);
  assert.match(page, /t\.roleNotSaved/);
});

test('R2: the avatar menu switches to the shop by name, or makes the Studio and switches', async () => {
  const shell = await read('../components/shell.tsx');
  assert.match(shell, /t\('persona\.toSeller', \{ shop: persona\.switchTo\.name \}\)/);
  assert.match(shell, /api\.post<\{ tenant_id: string \}>\('\/creators', \{ display_name/);
  assert.match(shell, /switchShop\(made\.tenant_id, '\/studio'\)/);
  const layout = await read('../components/shells/index.tsx');
  // A seller on a Studio page who owns a Studio is switched, not offered a new one.
  assert.match(layout, /workspaceKind\(t\) === 'CREATOR'/);
  assert.match(layout, /switchShop\(ownStudio\.id\)/);
});

test('R3: the checklist per kind, each item fixed inside its own app', () => {
  assert.deepEqual(VERIFY_ITEMS.SELLER, ['shop_name', 'category', 'phone', 'page_or_website', 'logo']);
  assert.deepEqual(VERIFY_ITEMS.CREATOR, ['photo', 'name', 'handle', 'niche', 'city', 'channel', 'receive_method']);
  for (const item of VERIFY_ITEMS.SELLER) assert.match(VERIFY_HREF[item], /^\/creators\//);
  for (const item of VERIFY_ITEMS.CREATOR) assert.match(VERIFY_HREF[item], /^\/studio\//);
  assert.equal(verifyHref('SELLER'), '/creators/account?s=verification');
  assert.equal(verifyHref('CREATOR'), '/studio/settings?s=verification');
});

test('R3: the state maps the same columns, also for an API without `verification`', () => {
  assert.equal(verificationState({ status: 'NONE' }), 'NOT_SUBMITTED');
  assert.equal(verificationState({ status: 'REQUESTED' }), 'IN_REVIEW');
  assert.equal(verificationState({ status: 'APPROVED' }), 'VERIFIED');
  assert.equal(verificationState({ status: 'DECLINED' }), 'NEEDS_CHANGES');
  assert.equal(
    verificationState({ status: 'NONE', verification: { state: 'IN_REVIEW', missing: [], reason: null } }),
    'IN_REVIEW',
  );
});

test('R3: no "Request access" anywhere; the card sits on both Homes and Settings', async () => {
  const strings = await read('../lib/personas.ts');
  assert.doesNotMatch(strings, /Request network access|net\.requestAgain|'net\.send'/);
  assert.doesNotMatch(strings, /review time|within \d+ (hours|days)/i);
  const access = await read('../components/network/Access.tsx');
  assert.doesNotMatch(access, /RequestAccessDrawer|ApprovalBanner|network\/access\/request/);
  assert.match(access, /t\(gate === 'declined' \? 'net\.declined' : 'net\.verify'\)/);
  const card = await read('../components/network/Verification.tsx');
  assert.match(card, /api\.post\('\/network\/verification\/submit'\)/);
  assert.match(card, /id="verification"/);
  for (const page of ['../components/studio/GetVerified.tsx', '../components/seller/settings/panels.tsx']) assert.match(await read(page), /<VerificationCard|\/network\/verification\/submit/, page);
  // Seller final (D4): on Home and on the shop page the blue tick is one of the steps.
  for (const page of ['../components/seller/home/NewShop.tsx', '../components/seller/shop/ShopPage.tsx']) assert.match(await read(page), /tick\.ask\(\)/, page);
  assert.match(await read('../components/seller/useTick.ts'), /api\.post\('\/network\/verification\/submit'\)/);
  // Studio final (D13): on the creator's Home the setup line leads to it instead.
  assert.match(await read('../app/(app)/(studio)/studio/page.tsx'), /<SetupLine access=/);
});

test('R3: staff verify or ask for changes on the "Verification" page, with the test marker', async () => {
  const admin = await read('../app/admin/access-requests/page.tsx');
  assert.match(admin, /<PageHead title=\"Verification\"/);
  assert.match(admin, /approve \? 'verify' : 'request-changes'/);
  assert.match(admin, /data-testid="access-test-marker"/);
  assert.match(admin, /query\.set\('test', next\.test\)/);
  assert.doesNotMatch(admin, />\s*(Approve|Decline)\s*</);
});

test('R3: the shop profile and Settings stay open before verification; the phone is on the profile', async () => {
  const layout = await read('../app/(app)/(seller)/creators/layout.tsx');
  assert.match(layout, /path\.startsWith\('\/creators\/shop-profile'\)/);
  const part = await read('../components/seller/shop/EditPart.tsx');
  assert.match(part, /setDraft\(\{ whatsapp_number: event\.target\.value \}\)/);
  assert.match(part, /part === 'phone'/);
});
