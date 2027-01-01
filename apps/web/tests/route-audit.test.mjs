import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';

import { audit } from '../scripts/route-audit.mjs';
import { workspaceRoutes } from '../workspace-routes.mjs';

// R2 F1 (docs/build/FIXES_R2_PROMPT.md, R5): the static route audit stays clean.
const result = await audit();

test('every internal link resolves to a page or a redirect', () => {
  assert.deepEqual(result.unknown, []);
});

test('there are no catch-all pages, so no link lands in one', () => {
  const catchAlls = result.routes.filter((r) => r.segments.some((s) => s.startsWith('[...') || s.startsWith('[[...')));
  assert.deepEqual(catchAlls.map((r) => r.file), []);
  assert.deepEqual(result.catchAll, []);
});

test('links stay inside their app (R5 exceptions are listed in the script)', () => {
  assert.deepEqual(result.leaves, []);
});

test('old Creators paths redirect to the Creators tabs (D9)', () => {
  const to = (source) => result.redirects.find((r) => r.source === source)?.destination;
  assert.equal(to('/creators'), '/creators/explore');
  assert.equal(to('/creators/discover'), '/creators/explore'); // M1: Recommended folds into For you
  assert.ok(result.routes.some((r) => r.url === '/creators/explore'));
  // Seller final (D1): the old lists are parts of Work, Orders and Payments (`old-routes.mjs`).
  for (const old of ['/creators/deals', '/creators/applications', '/creators/contracts', '/creators/hires', '/creators/campaigns', '/creators/disputes']) {
    assert.ok(to(old), old);
    assert.ok(!result.routes.some((r) => r.url === old), `${old} has no page of its own`);
  }
});

test('the apex path set is unchanged (39 paths: 38 and, with online payments, /billing; the staff panel is not one of them)', () => {
  const routes = workspaceRoutes().sort();
  assert.equal(routes.length, 39);
  const before = routes.filter((route) => route !== 'billing');
  assert.equal(createHash('sha256').update(JSON.stringify(before)).digest('hex').slice(0, 12), '6079bda014b5');
});
